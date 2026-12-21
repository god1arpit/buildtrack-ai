import React, { useEffect, useRef, useState } from "react";
import { Camera, CameraOff, Circle, Square, Video } from "lucide-react";
import { previewLiveRoadFrame } from "../api/api";

const chooseRecorderMimeType = () => {
  if (typeof MediaRecorder === "undefined") return "";
  return ["video/webm;codecs=vp9", "video/webm;codecs=vp8", "video/webm", "video/mp4"]
    .find((type) => MediaRecorder.isTypeSupported(type)) || "";
};

export default function LiveRoadCamera({ onRecorded, compact = false }) {
  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const recorderRef = useRef(null);
  const chunksRef = useRef([]);
  const timerRef = useRef(null);
  const recordingTimerRef = useRef(null);
  const loopActiveRef = useRef(false);
  const overlayUrlRef = useRef(null);
  const [isLive, setIsLive] = useState(false);
  const [isRecording, setIsRecording] = useState(false);
  const [isAnalyzingFrame, setIsAnalyzingFrame] = useState(false);
  const [overlayUrl, setOverlayUrl] = useState("");
  const [roadCoveragePct, setRoadCoveragePct] = useState(null);
  const [error, setError] = useState("");

  const captureLiveFrame = async () => {
    const video = videoRef.current;
    if (!video || video.readyState < 2 || !video.videoWidth || !video.videoHeight) return;
    const maxWidth = 720;
    const scale = Math.min(1, maxWidth / video.videoWidth);
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(video.videoWidth * scale));
    canvas.height = Math.max(1, Math.round(video.videoHeight * scale));
    const context = canvas.getContext("2d", { alpha: false });
    context.drawImage(video, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.68));
    if (!blob) return;

    setIsAnalyzingFrame(true);
    try {
      const result = await previewLiveRoadFrame(new File([blob], "live-camera-frame.jpg", { type: "image/jpeg" }));
      const nextUrl = URL.createObjectURL(result.image);
      if (overlayUrlRef.current) URL.revokeObjectURL(overlayUrlRef.current);
      overlayUrlRef.current = nextUrl;
      setOverlayUrl(nextUrl);
      setRoadCoveragePct(result.roadCoveragePct);
      setError("");
    } catch (requestError) {
      setError(requestError.response?.data?.detail || "Live AI frame could not be reached. Check the AI service connection.");
    } finally {
      setIsAnalyzingFrame(false);
    }
  };

  const runLiveLoop = async () => {
    if (!loopActiveRef.current) return;
    await captureLiveFrame();
    if (loopActiveRef.current) timerRef.current = window.setTimeout(runLiveLoop, 1600);
  };

  const startCamera = async () => {
    setError("");
    if (!navigator.mediaDevices?.getUserMedia) {
      setError("Camera access needs HTTPS or localhost and a browser with camera support.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: false,
      });
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
      setIsLive(true);
      loopActiveRef.current = true;
      runLiveLoop();
    } catch (cameraError) {
      setError(cameraError.name === "NotAllowedError"
        ? "Camera permission was denied. Allow camera access in the browser, then try again."
        : cameraError.message || "Could not start the camera.");
    }
  };

  const startRecording = () => {
    const stream = streamRef.current;
    if (!stream || typeof MediaRecorder === "undefined") {
      setError("This browser cannot record the live camera. You can still use live preview or upload a video.");
      return;
    }
    try {
      chunksRef.current = [];
      const mimeType = chooseRecorderMimeType();
      const recorderOptions = { videoBitsPerSecond: 1200000 };
      if (mimeType) recorderOptions.mimeType = mimeType;
      const recorder = new MediaRecorder(stream, recorderOptions);
      recorderRef.current = recorder;
      recorder.ondataavailable = (event) => {
        if (event.data?.size) chunksRef.current.push(event.data);
      };
      recorder.onstop = () => {
        if (recordingTimerRef.current) window.clearTimeout(recordingTimerRef.current);
        const type = recorder.mimeType || "video/webm";
        const blob = new Blob(chunksRef.current, { type });
        if (blob.size) {
          const extension = type.includes("mp4") ? "mp4" : "webm";
          onRecorded?.(new File([blob], `buildtrack-live-road.${extension}`, { type }));
        }
        chunksRef.current = [];
        setIsRecording(false);
      };
      recorder.start(1000);
      setIsRecording(true);
      recordingTimerRef.current = window.setTimeout(() => {
        setError("45-second recording limit reached. The clip is being measured now.");
        if (recorder.state !== "inactive") recorder.stop();
      }, 45000);
      setError("");
    } catch (recordError) {
      setError(recordError.message || "Could not start video recording.");
    }
  };

  const stopRecording = () => {
    if (recordingTimerRef.current) window.clearTimeout(recordingTimerRef.current);
    if (recorderRef.current && recorderRef.current.state !== "inactive") recorderRef.current.stop();
  };

  const stopCamera = () => {
    stopRecording();
    loopActiveRef.current = false;
    if (timerRef.current) window.clearTimeout(timerRef.current);
    if (recordingTimerRef.current) window.clearTimeout(recordingTimerRef.current);
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    if (overlayUrlRef.current) URL.revokeObjectURL(overlayUrlRef.current);
    overlayUrlRef.current = null;
    setOverlayUrl("");
    if (videoRef.current) videoRef.current.srcObject = null;
    setIsLive(false);
    setRoadCoveragePct(null);
  };

  useEffect(() => () => {
    loopActiveRef.current = false;
    if (timerRef.current) window.clearTimeout(timerRef.current);
    if (recordingTimerRef.current) window.clearTimeout(recordingTimerRef.current);
    if (recorderRef.current && recorderRef.current.state !== "inactive") recorderRef.current.stop();
    streamRef.current?.getTracks().forEach((track) => track.stop());
    if (overlayUrlRef.current) URL.revokeObjectURL(overlayUrlRef.current);
  }, []);

  return (
    <section className={`rounded-2xl border border-zinc-800 bg-zinc-950/70 p-4 ${compact ? "space-y-3" : "space-y-4"}`}>
      <div className="flex items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-bold text-white flex items-center gap-2"><Camera className="w-4 h-4 text-emerald-400" /> Live camera road scan</h3>
          <p className="mt-1 text-[11px] text-zinc-400">YOLO updates the road mask while the camera is on. Record to save a clip and run full measurements.</p>
        </div>
        {isLive && <span className="shrink-0 rounded-full bg-emerald-500/15 px-2.5 py-1 text-[10px] font-bold text-emerald-300">LIVE</span>}
      </div>

      <div className="relative aspect-video overflow-hidden rounded-xl border border-zinc-800 bg-black">
        <video ref={videoRef} autoPlay playsInline muted className={`h-full w-full object-contain ${isLive ? "" : "hidden"}`} />
        {isLive && overlayUrl && (
          <img src={overlayUrl} alt="Live YOLO road segmentation" className="pointer-events-none absolute inset-0 h-full w-full object-contain opacity-70" />
        )}
        {!isLive && <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 text-zinc-500"><CameraOff className="h-8 w-8" /><span className="text-xs">Start the camera to see live road segmentation</span></div>}
        {isLive && roadCoveragePct !== null && <span className="absolute left-2 top-2 rounded-lg border border-emerald-700/60 bg-zinc-950/85 px-2.5 py-1 text-[10px] font-bold text-emerald-300">Road mask: {roadCoveragePct}%{isAnalyzingFrame ? " · updating" : ""}</span>}
      </div>

      <div className="flex flex-wrap gap-2">
        {!isLive ? (
          <button type="button" onClick={startCamera} className="rounded-xl bg-green-800 px-3 py-2 text-xs font-bold text-white hover:bg-green-700"><Camera className="mr-1.5 inline h-4 w-4" /> Start live camera</button>
        ) : (
          <>
            {!isRecording ? (
              <button type="button" onClick={startRecording} className="rounded-xl bg-rose-700 px-3 py-2 text-xs font-bold text-white hover:bg-rose-600"><Circle className="mr-1.5 inline h-3.5 w-3.5 fill-current" /> Record clip</button>
            ) : (
              <button type="button" onClick={stopRecording} className="rounded-xl bg-zinc-700 px-3 py-2 text-xs font-bold text-white hover:bg-zinc-600"><Square className="mr-1.5 inline h-3.5 w-3.5 fill-current" /> Stop & measure recording</button>
            )}
            <button type="button" onClick={stopCamera} className="rounded-xl border border-zinc-700 px-3 py-2 text-xs font-bold text-zinc-200 hover:bg-zinc-900"><CameraOff className="mr-1.5 inline h-4 w-4" /> Stop camera</button>
          </>
        )}
        {isRecording && <span className="flex items-center gap-1.5 px-2 text-xs font-bold text-rose-300"><Video className="h-4 w-4" /> Recording</span>}
      </div>

      {error && <p role="status" className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-2.5 text-[11px] text-rose-300">{error}</p>}
    </section>
  );
}
