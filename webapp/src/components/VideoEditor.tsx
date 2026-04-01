"use client";

import { useState, useRef, useEffect, MouseEvent } from "react";
import styles from "./VideoEditor.module.css";

interface Coordinate {
  x: number;
  y: number;
  label: number; // 1 = positive (include), 0 = negative (exclude)
}

interface VideoEditorProps {
  videoUrl: string;
  onReset: () => void;
}

interface Sam2Result {
  mask_path: string;
  video_path: string;
  session_id: string;
  preview_path: string;
}

type Status = "idle" | "segmenting" | "previewing" | "inpainting" | "done";

export default function VideoEditor({ videoUrl, onReset }: VideoEditorProps) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  
  const [points, setPoints] = useState<Coordinate[]>([]);
  const [status, setStatus] = useState<Status>("idle");
  const [resultVideoUrl, setResultVideoUrl] = useState<string | null>(null);
  const [previewVideoUrl, setPreviewVideoUrl] = useState<string | null>(null);
  const [sam2Result, setSam2Result] = useState<Sam2Result | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);

  // Sync canvas size to video display size
  useEffect(() => {
    const handleResize = () => {
      if (videoRef.current && canvasRef.current) {
        canvasRef.current.width = videoRef.current.clientWidth;
        canvasRef.current.height = videoRef.current.clientHeight;
        drawPoints();
      }
    };

    window.addEventListener("resize", handleResize);
    if (videoRef.current) {
      videoRef.current.addEventListener("loadedmetadata", handleResize);
    }

    return () => {
      window.removeEventListener("resize", handleResize);
      if (videoRef.current) {
        videoRef.current.removeEventListener("loadedmetadata", handleResize);
      }
    };
  }, [points]);

  const getDisplayedVideoRect = () => {
    const video = videoRef.current;
    if (!video) return null;
    const canvas = canvasRef.current;
    if (!canvas) return null;

    const Wv = video.videoWidth;
    const Hv = video.videoHeight;
    const Wc = canvas.width;
    const Hc = canvas.height;

    if (Wv === 0 || Hv === 0) return null;

    const videoRatio = Wv / Hv;
    const containerRatio = Wc / Hc;

    let Wd, Hd, Ox, Oy;
    if (videoRatio > containerRatio) {
      Wd = Wc;
      Hd = Wc / videoRatio;
      Ox = 0;
      Oy = (Hc - Hd) / 2;
    } else {
      Hd = Hc;
      Wd = Hc * videoRatio;
      Ox = (Wc - Wd) / 2;
      Oy = 0;
    }

    return { Wd, Hd, Ox, Oy, Wv, Hv };
  };

  const drawPoints = () => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;

    ctx.clearRect(0, 0, canvas.width, canvas.height);

    const rect = getDisplayedVideoRect();
    if (!rect) return;

    points.forEach((point) => {
      ctx.save();
      ctx.beginPath();

      const scale = rect.Wd / rect.Wv;
      const displayX = (point.x * scale) + rect.Ox;
      const displayY = (point.y * scale) + rect.Oy;

      ctx.arc(displayX, displayY, 6, 0, 2 * Math.PI);

      if (point.label === 1) {
        ctx.fillStyle = "rgba(0, 240, 255, 0.8)";
        ctx.shadowColor = "rgba(0, 240, 255, 0.5)";
      } else {
        ctx.fillStyle = "rgba(255, 51, 102, 0.8)";
        ctx.shadowColor = "rgba(255, 51, 102, 0.5)";
      }

      ctx.fill();
      ctx.shadowBlur = 10;
      ctx.lineWidth = 2;
      ctx.strokeStyle = "#ffffff";
      ctx.stroke();
      ctx.restore();
    });
  };

  useEffect(() => {
    drawPoints();
  }, [points]);

  const handleCanvasClick = (e: MouseEvent<HTMLCanvasElement>) => {
    if (status !== "idle") return;

    const canvas = canvasRef.current;
    if (!canvas) return;

    const canvasRect = canvas.getBoundingClientRect();
    const x = e.clientX - canvasRect.left;
    const y = e.clientY - canvasRect.top;

    const rect = getDisplayedVideoRect();
    if (!rect) return;

    if (x < rect.Ox || x > rect.Ox + rect.Wd || y < rect.Oy || y > rect.Oy + rect.Hd) return;

    const scale = rect.Wv / rect.Wd;
    const videoX = (x - rect.Ox) * scale;
    const videoY = (y - rect.Oy) * scale;

    setPoints([...points, { x: videoX, y: videoY, label: 1 }]);
  };

  const handleContextMenu = (e: MouseEvent<HTMLCanvasElement>) => {
    e.preventDefault();
    if (status !== "idle") return;

    const canvas = canvasRef.current;
    if (!canvas) return;

    const canvasRect = canvas.getBoundingClientRect();
    const x = e.clientX - canvasRect.left;
    const y = e.clientY - canvasRect.top;

    const rect = getDisplayedVideoRect();
    if (!rect) return;

    if (x < rect.Ox || x > rect.Ox + rect.Wd || y < rect.Oy || y > rect.Oy + rect.Hd) return;

    const scale = rect.Wv / rect.Wd;
    const videoX = (x - rect.Ox) * scale;
    const videoY = (y - rect.Oy) * scale;

    setPoints([...points, { x: videoX, y: videoY, label: 0 }]);
  };

  const clearPoints = () => {
    setPoints([]);
  };

  const getCurrentFrameIndex = (): number => {
    const video = videoRef.current;
    if (!video) return 0;
    return Math.round(video.currentTime * 30);
  };

  // Step 1: Run SAM2 segmentation
  const handleSegment = async () => {
    if (points.length === 0) return;

    try {
      setStatus("segmenting");
      
      const videoRes = await fetch(videoUrl);
      const videoBlob = await videoRes.blob();
      
      const sam2Data = new FormData();
      sam2Data.append("video", videoBlob, "upload.mp4");
      sam2Data.append("points", JSON.stringify(points));
      sam2Data.append("frame_idx", String(getCurrentFrameIndex()));

      const sam2Response = await fetch("http://127.0.0.1:8000/api/sam2", {
        method: "POST",
        body: sam2Data,
      });

      if (!sam2Response.ok) {
        const err = await sam2Response.json().catch(() => ({}));
        throw new Error(err.detail || "SAM2 processing failed");
      }

      const result: Sam2Result = await sam2Response.json();
      setSam2Result(result);
      setSessionId(result.session_id);

      // Fetch the preview video
      const previewResponse = await fetch(
        `http://127.0.0.1:8000/api/download?path=${encodeURIComponent(result.preview_path)}`
      );
      const previewBlob = await previewResponse.blob();
      setPreviewVideoUrl(URL.createObjectURL(previewBlob));

      setStatus("previewing");
    } catch (error) {
      console.error(error);
      alert(`Segmentation failed: ${error instanceof Error ? error.message : "Unknown error"}`);
      setStatus("idle");
    }
  };

  // Step 2: User confirmed mask — run ProPainter
  const handleProceedInpaint = async () => {
    if (!sam2Result) return;

    try {
      setStatus("inpainting");

      const propainterData = new FormData();
      propainterData.append("video_path", sam2Result.video_path);
      propainterData.append("mask_path", sam2Result.mask_path);

      const propainterResponse = await fetch("http://127.0.0.1:8000/api/propainter", {
        method: "POST",
        body: propainterData,
      });

      if (!propainterResponse.ok) {
        const err = await propainterResponse.json().catch(() => ({}));
        throw new Error(err.detail || "ProPainter processing failed");
      }

      const propainterResult = await propainterResponse.json();
      const resultPath = propainterResult.result_path;

      const downloadResponse = await fetch(
        `http://127.0.0.1:8000/api/download?path=${encodeURIComponent(resultPath)}`
      );
      const resultBlob = await downloadResponse.blob();
      setResultVideoUrl(URL.createObjectURL(resultBlob));

      // Clean up preview
      if (previewVideoUrl) URL.revokeObjectURL(previewVideoUrl);
      setPreviewVideoUrl(null);
      setStatus("done");
    } catch (error) {
      console.error(error);
      alert(`Inpainting failed: ${error instanceof Error ? error.message : "Unknown error"}`);
      setStatus("previewing"); // Go back to preview so user can retry
    }
  };

  // User rejected mask — go back to point selection
  const handleRetrySegment = () => {
    if (previewVideoUrl) URL.revokeObjectURL(previewVideoUrl);
    setPreviewVideoUrl(null);
    setSam2Result(null);
    setStatus("idle");
  };

  const handleDownload = (url: string | null, filename: string) => {
    if (!url) return;
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  };

  const handleReset = async () => {
    if (sessionId) {
      try {
        const cleanupData = new FormData();
        cleanupData.append("session_id", sessionId);
        await fetch("http://127.0.0.1:8000/api/cleanup", {
          method: "POST",
          body: cleanupData,
        });
      } catch { /* ignore */ }
    }
    if (previewVideoUrl) URL.revokeObjectURL(previewVideoUrl);
    if (resultVideoUrl) URL.revokeObjectURL(resultVideoUrl);
    onReset();
  };

  // Determine which video to show
  const displayedVideo = resultVideoUrl ?? previewVideoUrl ?? null;

  return (
    <div className={styles.editor}>
      <div className={styles.videoContainer}>
        {displayedVideo ? (
          <video 
            src={displayedVideo} 
            className={styles.video} 
            controls 
            autoPlay 
            loop 
          />
        ) : (
          <>
            <video
              ref={videoRef}
              src={videoUrl}
              className={styles.video}
              controls
            />
            {status === "idle" && (
              <canvas
                ref={canvasRef}
                className={styles.canvas}
                onClick={handleCanvasClick}
                onContextMenu={handleContextMenu}
              />
            )}
          </>
        )}
      </div>

      <div className={styles.controls}>
        <div className={styles.status}>
          <div className={`${styles.statusIndicator} ${
            status === "segmenting" || status === "inpainting" ? styles.processing : 
            status === "done" ? styles.success :
            status === "previewing" ? styles.preview : ""
          }`} />
          <span>
            {status === "idle" && (points.length === 0 
              ? "Left-click to select, right-click to deselect" 
              : `${points.length} point${points.length > 1 ? "s" : ""} (${points.filter(p => p.label === 1).length}+, ${points.filter(p => p.label === 0).length}−)`
            )}
            {status === "segmenting" && "Generating mask with SAM 2..."}
            {status === "previewing" && "Review the mask overlay — proceed or retry"}
            {status === "inpainting" && "Inpainting video with ProPainter..."}
            {status === "done" && "✅ Magic Eraser Complete"}
          </span>
        </div>

        <div className={styles.buttonGroup}>
          {status === "idle" && (
            <>
              <button 
                className={`${styles.btn} ${styles.btnSecondary}`} 
                onClick={() => handleDownload(videoUrl, "original_video.mp4")}
              >
                ↓ Download Original
              </button>
              <button 
                className={`${styles.btn} ${styles.btnSecondary}`} 
                onClick={clearPoints}
                disabled={points.length === 0}
              >
                Clear Points
              </button>
              <button 
                className={`${styles.btn} ${styles.btnPrimary}`} 
                onClick={handleSegment}
                disabled={points.length === 0}
              >
                ✨ Generate Mask
              </button>
            </>
          )}

          {status === "previewing" && (
            <>
              <button 
                className={`${styles.btn} ${styles.btnSecondary}`} 
                onClick={() => handleDownload(previewVideoUrl, "mask_preview.mp4")}
              >
                ↓ Download Preview
              </button>
              <button 
                className={`${styles.btn} ${styles.btnSecondary}`} 
                onClick={handleRetrySegment}
              >
                ← Retry
              </button>
              <button 
                className={`${styles.btn} ${styles.btnPrimary}`} 
                onClick={handleProceedInpaint}
              >
                ✓ Proceed to Erase
              </button>
            </>
          )}

          {status === "done" && (
            <>
              <button 
                className={`${styles.btn} ${styles.btnSecondary}`} 
                onClick={() => handleDownload(resultVideoUrl, "erased_result.mp4")}
              >
                ↓ Download Result
              </button>
              <button className={`${styles.btn} ${styles.btnPrimary}`} onClick={handleReset}>
                Start New Video
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
