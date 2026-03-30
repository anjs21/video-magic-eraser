import os
import json
import uuid
import asyncio
import asyncio.subprocess
import shutil
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
import yaml

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

WORKSPACE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMP_DIR = os.path.join(WORKSPACE_DIR, "tmp")
os.makedirs(TEMP_DIR, exist_ok=True)

CONFIG_PATH = os.path.join(WORKSPACE_DIR, "..", "config.yaml")

def load_config():
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r") as f:
                return yaml.safe_load(f) or {}
        except Exception as e:
            print(f"Failed to load config.yaml: {e}")
    return {}

app_config = load_config()

async def run_subprocess_with_progress(cmd, cwd, session_id, stage_name):
    """Run a subprocess asynchronously and yield progress lines via SSE format."""
    process = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=cwd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    
    stdout_lines = []
    stderr_lines = []
    
    async def read_stream(stream, collector):
        while True:
            line = await stream.readline()
            if not line:
                break
            collector.append(line.decode("utf-8", errors="replace").rstrip())
    
    await asyncio.gather(
        read_stream(process.stdout, stdout_lines),
        read_stream(process.stderr, stderr_lines),
    )
    
    returncode = await process.wait()
    
    if returncode != 0:
        error_msg = "\n".join(stderr_lines[-20:])  # last 20 lines of stderr
        print(f"[{session_id}] {stage_name} failed:\n{error_msg}")
        raise HTTPException(status_code=500, detail=f"{stage_name} failed: {error_msg}")
    
    return stdout_lines


@app.post("/api/sam2")
async def process_sam2(
    video: UploadFile = File(...),
    points: str = Form(...),
    frame_idx: int = Form(0),
):
    """
    Receives an uploaded video, a JSON string of points, and a frame index.
    Runs SAM2 and returns the path to the generated mask directory.
    """
    session_id = str(uuid.uuid4())
    session_dir = os.path.join(TEMP_DIR, session_id)
    os.makedirs(session_dir, exist_ok=True)
    
    video_path = os.path.join(session_dir, "input_video.mp4")
    points_path = os.path.join(session_dir, "points.json")
    mask_dir = os.path.join(session_dir, "masks")

    try:
        with open(video_path, "wb") as buffer:
            shutil.copyfileobj(video.file, buffer)

        # Downscale video to 480p and trim to max 4 seconds for performance
        import cv2
        cap = cv2.VideoCapture(video_path)
        orig_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        orig_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = cap.get(cv2.CAP_PROP_FPS) or 30

        target_h = app_config.get("max_resolution", 480)
        if orig_h > target_h:
            scale = target_h / orig_h
            new_w = int(orig_w * scale)
            if new_w % 2 != 0:
                new_w -= 1
            new_h = target_h
        else:
            new_w, new_h = orig_w, orig_h

        video_480p_path = os.path.join(session_dir, "input_480p.mp4")
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        out = cv2.VideoWriter(video_480p_path, fourcc, fps, (new_w, new_h))
        
        max_duration = app_config.get("max_length", 2)
        max_frames = int(fps * max_duration)
        frame_count = 0
        
        while True:
            ret, frame = cap.read()
            if not ret or frame_count >= max_frames:
                break
                
            if orig_h > target_h:
                frame = cv2.resize(frame, (new_w, new_h), interpolation=cv2.INTER_AREA)
                
            out.write(frame)
            frame_count += 1
            
        out.release()
        cap.release()
        
        video_path = video_480p_path

        # Scale user click coordinates from original resolution to processing resolution
        scale_x = new_w / orig_w
        scale_y = new_h / orig_h

        points_data = json.loads(points)
        for p in points_data:
            p["x"] = p["x"] * scale_x
            p["y"] = p["y"] * scale_y
        with open(points_path, "w") as f:
            json.dump(points_data, f)
            
        print(f"[{session_id}] Running SAM2 on {video_path} ({new_w}x{new_h}) with {len(points_data)} points on frame {frame_idx}")
        
        cmd = [
            "python3", os.path.join(WORKSPACE_DIR, "run_sam2.py"),
            "--video", video_path,
            "--points", points_path,
            "--output", mask_dir,
            "--frame_idx", str(frame_idx),
        ]
        
        await run_subprocess_with_progress(cmd, WORKSPACE_DIR, session_id, "SAM2")

        # Generate a mask preview video: original frames + colored mask overlay
        import cv2
        import numpy as np
        from moviepy import ImageSequenceClip
        
        preview_path = os.path.join(session_dir, "mask_preview.mp4")
        cap = cv2.VideoCapture(video_path)
        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        
        frames_out = []
        mask_files = sorted(os.listdir(mask_dir))
        for mf in mask_files:
            ret, frame = cap.read()
            if not ret:
                break
            
            mask = cv2.imread(os.path.join(mask_dir, mf), cv2.IMREAD_GRAYSCALE)
            if mask is not None:
                # Resize mask to match frame if needed
                if mask.shape[:2] != (h, w):
                    mask = cv2.resize(mask, (w, h), interpolation=cv2.INTER_NEAREST)
                # Create magenta overlay where mask > 0
                overlay = frame.copy()
                overlay[mask > 127] = (
                    overlay[mask > 127] * 0.5 +
                    np.array([200, 50, 200], dtype=np.uint8) * 0.5
                ).astype(np.uint8)
                # Convert BGR (OpenCV) to RGB (MoviePy expects RGB)
                frames_out.append(cv2.cvtColor(overlay, cv2.COLOR_BGR2RGB))
            else:
                frames_out.append(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))

        cap.release()
        
        if frames_out:
            clip = ImageSequenceClip(frames_out, fps=fps)
            # Use libx264 for universal browser compatibility
            clip.write_videofile(preview_path, codec="libx264", audio=False, logger=None)
        else:
            raise HTTPException(status_code=500, detail="Failed to generate preview frames")
        print(f"[{session_id}] Mask preview generated at {preview_path}")

        return {
            "mask_path": mask_dir,
            "session_id": session_id,
            "video_path": video_path,
            "preview_path": preview_path,
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error in /api/sam2: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/propainter")
async def process_propainter(video_path: str = Form(...), mask_path: str = Form(...)):
    """
    Takes local paths generated by SAM2 and runs ProPainter.
    Returns the inpainted video path.
    """
    # Validate that paths are within TEMP_DIR to prevent path traversal
    for p in [video_path, mask_path]:
        resolved = os.path.realpath(p)
        if not resolved.startswith(os.path.realpath(TEMP_DIR)):
            raise HTTPException(status_code=403, detail="Access denied: paths must be within temp directory")

    session_id = str(uuid.uuid4())
    output_dir = os.path.join(TEMP_DIR, "propainter_out_" + session_id)
    os.makedirs(output_dir, exist_ok=True)
    
    try:
        print(f"[{session_id}] Running ProPainter on {video_path} using mask {mask_path}")
        
        cmd = [
            "python3", "inference_propainter.py",
            "--video", video_path,
            "--mask", mask_path,
            "--output", output_dir,
            "--fp16",
            "--subvideo_length", "40",
            "--raft_iter", "12",
        ]
        
        await run_subprocess_with_progress(
            cmd, os.path.join(WORKSPACE_DIR, "ProPainter"), session_id, "ProPainter"
        )
            
        # ProPainter outputs inpaint_out.mp4 (result) and masked_in.mp4 (visualization)
        # We want the inpainted result specifically
        output_mp4 = None
        for root, dirs, files in os.walk(output_dir):
            for file in files:
                if file == "inpaint_out.mp4":
                    output_mp4 = os.path.join(root, file)
                    break
            if output_mp4:
                break
                
        if not output_mp4:
            raise HTTPException(status_code=500, detail="ProPainter did not output a video file.")
            
        return {"result_path": output_mp4}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error in /api/propainter: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/download")
async def download_file(path: str):
    """Serve local files to the frontend — restricted to TEMP_DIR."""
    resolved = os.path.realpath(path)
    if not resolved.startswith(os.path.realpath(TEMP_DIR)):
        raise HTTPException(status_code=403, detail="Access denied")
    if os.path.exists(resolved):
        return FileResponse(resolved)
    raise HTTPException(status_code=404, detail="File not found")


@app.post("/api/cleanup")
async def cleanup_session(session_id: str = Form(...)):
    """Clean up temp files for a completed session."""
    session_dir = os.path.join(TEMP_DIR, session_id)
    resolved = os.path.realpath(session_dir)
    if not resolved.startswith(os.path.realpath(TEMP_DIR)):
        raise HTTPException(status_code=403, detail="Access denied")
    
    if os.path.isdir(resolved):
        shutil.rmtree(resolved, ignore_errors=True)
        return {"status": "cleaned"}
    return {"status": "not_found"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
