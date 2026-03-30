import os
import argparse
import json
import cv2
import torch
import numpy as np
from PIL import Image

# Import SAM2
import sys
# Make sure we can import from the cloned SAM2 repo
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "sam2"))
from sam2.build_sam import build_sam2_video_predictor

def extract_frames(video_path, output_dir):
    os.makedirs(output_dir, exist_ok=True)
    cap = cv2.VideoCapture(video_path)
    fps = cap.get(cv2.CAP_PROP_FPS)
    if fps == 0: fps = 30
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    
    frame_idx = 0
    while True:
        ret, frame = cap.read()
        if not ret: break
        # Save frame as JPEG formatted exactly as SAM2 expects (e.g. 00000.jpg)
        cv2.imwrite(os.path.join(output_dir, f"{frame_idx:05d}.jpg"), frame)
        frame_idx += 1
    cap.release()
    return fps, width, height, frame_idx

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", required=True)
    parser.add_argument("--points", required=True)
    parser.add_argument("--output", required=True, help="Output directory for per-frame mask PNGs")
    parser.add_argument("--frame_idx", type=int, default=0, help="Frame index where the points are placed")
    args = parser.parse_args()

    # Determine device
    device = "cuda" if torch.cuda.is_available() else "cpu"

    # Build predictor
    # We downloaded sam2.1_hiera_large.pt
    model_cfg = "configs/sam2.1/sam2.1_hiera_l.yaml"
    checkpoint = os.path.join(os.path.dirname(__file__), "sam2", "checkpoints", "sam2.1_hiera_large.pt")
    
    # Use proper autocast context manager
    if device == "cuda":
        if torch.cuda.get_device_properties(0).major >= 8:
            torch.backends.cuda.matmul.allow_tf32 = True
            torch.backends.cudnn.allow_tf32 = True

    predictor = build_sam2_video_predictor(model_cfg, checkpoint, device=device)

    # Prepare temp directory for frames
    tmp_dir = os.path.dirname(args.output.rstrip('/'))
    frames_dir = os.path.join(tmp_dir, "frames")
    
    # Output directory for per-frame mask PNGs (ProPainter expects this)
    mask_output_dir = args.output
    os.makedirs(mask_output_dir, exist_ok=True)
    
    print("Extracting frames...")
    fps, width, height, total_frames = extract_frames(args.video, frames_dir)
    
    # Load points
    with open(args.points, "r") as f:
        points_data = json.load(f)
        
    points = np.array([[p["x"], p["y"]] for p in points_data], dtype=np.float32)
    # 1 for positive click, 0 for negative
    labels = np.array([p.get("label", 1) for p in points_data], dtype=np.int32)
    
    # Which frame the user clicked on
    prompt_frame_idx = args.frame_idx
    
    print("Initializing state...")
    
    # Wrap inference in autocast context for bfloat16 on CUDA
    autocast_ctx = torch.autocast("cuda", dtype=torch.bfloat16) if device == "cuda" else nullcontext()
    
    with autocast_ctx:
        inference_state = predictor.init_state(video_path=frames_dir)
        
        print(f"Adding prompts on frame {prompt_frame_idx}...")
        # Add points to the specified frame
        _, out_obj_ids, out_mask_logits = predictor.add_new_points_or_box(
            inference_state=inference_state,
            frame_idx=prompt_frame_idx,
            obj_id=1,
            points=points,
            labels=labels,
        )
        
        print("Propagating in video...")
        # Dictionary to hold the generated masks for each frame
        video_segments = {}
        for out_frame_idx, out_obj_ids, out_mask_logits in predictor.propagate_in_video(inference_state):
            video_segments[out_frame_idx] = {
                out_obj_id: (out_mask_logits[i] > 0.0).cpu().numpy()
                for i, out_obj_id in enumerate(out_obj_ids)
            }
    
    print("Writing per-frame mask PNGs...")
    for i in range(total_frames):
        if i in video_segments and 1 in video_segments[i]:
            mask = video_segments[i][1][0]  # shape (H, W) boolean
            mask_img = (mask * 255).astype(np.uint8)
        else:
            mask_img = np.zeros((height, width), dtype=np.uint8)
        
        # Save as PNG — ProPainter's read_mask() expects image files in a folder
        cv2.imwrite(os.path.join(mask_output_dir, f"{i:05d}.png"), mask_img)

    print(f"Done. Saved {total_frames} mask frames to {mask_output_dir}")


# Python 3.6 compat: contextlib.nullcontext was added in 3.7
try:
    from contextlib import nullcontext
except ImportError:
    from contextlib import contextmanager
    @contextmanager
    def nullcontext():
        yield


if __name__ == "__main__":
    main()
