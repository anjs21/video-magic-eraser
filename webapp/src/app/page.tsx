"use client";

import styles from "./page.module.css";
import { useState } from "react";
import VideoUploader from "@/components/VideoUploader";
import VideoEditor from "@/components/VideoEditor";

export default function Home() {
  const [videoUrl, setVideoUrl] = useState<string | null>(null);

  const handleVideoUpload = (url: string) => {
    setVideoUrl(url);
  };

  const handleReset = () => {
    setVideoUrl(null);
  };

  return (
    <main className={styles.main}>
      <header className={styles.hero}>
        <h1 className={styles.title}>
          Video <span className="gradient-text-accent">Magic Eraser</span>
        </h1>
        <p className={styles.subtitle}>
          Remove anything from your videos with a single click. Powered by SAM 2 and ProPainter.
        </p>
      </header>

      {!videoUrl ? (
        <VideoUploader onUpload={handleVideoUpload} />
      ) : (
        <VideoEditor videoUrl={videoUrl} onReset={handleReset} />
      )}
    </main>
  );
}
