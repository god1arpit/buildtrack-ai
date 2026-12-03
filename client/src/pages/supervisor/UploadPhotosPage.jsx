import React, { useState, useEffect } from "react";
import { useSearchParams, useNavigate } from "react-router-dom";
import api, { isMediaVideo } from "../../api/api";
import { Camera, ArrowLeft, Upload, PlayCircle, FileImage } from "lucide-react";

export const UploadPhotosPage = () => {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const [projects, setProjects] = useState([]);
  const [selectedProjectId, setSelectedProjectId] = useState(searchParams.get("projectId") || "");
  const [category, setCategory] = useState("progress");
  const [description, setDescription] = useState("");
  const [imageUrl, setImageUrl] = useState("");
  const [loading, setLoading] = useState(false);
  const [uploaded, setUploaded] = useState(false);
  const [file, setFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [error, setError] = useState("");

  const isVideo = isMediaVideo(previewUrl, file);

  useEffect(() => {
    const fetchProjects = async () => {
      try {
        const res = await api.get("/projects");
        setProjects(res.data || []);
        if (!selectedProjectId && res.data?.length > 0) {
          setSelectedProjectId(res.data[0]._id);
        }
      } catch (e) {
        console.error(e);
      }
    };
    fetchProjects();
  }, []);

  // Revoke blob object URLs so large video previews don't leak memory.
  useEffect(() => {
    return () => {
      if (previewUrl?.startsWith("blob:")) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  const handleFileChange = (e) => {
    const selectedFile = e.target.files[0];
    if (!selectedFile) return;
    if (selectedFile.size > 50 * 1024 * 1024) {
      setError(`"${selectedFile.name}" is ${(selectedFile.size / (1024 * 1024)).toFixed(0)} MB. Maximum upload size is 50 MB — trim the video or share a link instead.`);
      e.target.value = "";
      return;
    }
    setError("");
    if (previewUrl?.startsWith("blob:")) URL.revokeObjectURL(previewUrl);
    setFile(selectedFile);
    setPreviewUrl(URL.createObjectURL(selectedFile));
    setImageUrl(""); // Clear URL input if file is selected
  };

  const handleUpload = async (e) => {
    e.preventDefault();
    if (!imageUrl && !file) return;
    if (!selectedProjectId) {
      setError("Select a construction site first.");
      return;
    }

    try {
      setLoading(true);
      setError("");

      const formData = new FormData();
      formData.append("projectId", selectedProjectId);
      formData.append("category", category);
      formData.append("description", description);
      formData.append("date", new Date().toISOString().split("T")[0]);

      if (file) {
        formData.append("photo", file);
      } else {
        formData.append("imageUrl", imageUrl);
      }

      await api.post("/photos", formData, {
        headers: { "Content-Type": "multipart/form-data" },
        timeout: 120000, // large videos need more than the default 30s
      });

      setUploaded(true);
      setTimeout(() => navigate("/supervisor"), 1500);
    } catch (err) {
      console.error(err);
      const detail = err.response?.data?.message || err.message;
      setError(
        err.code === "ERR_NETWORK"
          ? "Upload timed out or lost connection. Try a smaller file or check the server."
          : `Failed to upload media: ${detail}`
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6 max-w-2xl mx-auto pb-16 text-xs">
      <button
        onClick={() => navigate("/supervisor")}
        className="inline-flex items-center gap-1.5 text-zinc-400 hover:text-white"
      >
        <ArrowLeft className="w-4 h-4" />
        Back to Supervisor Home
      </button>

      <div className="card-glow p-6 space-y-4">
        <div className="flex items-center gap-3">
          <div className="p-3 bg-purple-950/40 text-purple-400 rounded-2xl border border-purple-900/50">
            <Camera className="w-6 h-6" />
          </div>
          <div>
            <h1 className="text-xl font-bold text-white">Upload Site Media</h1>
            <p className="text-zinc-400">Capture photos or videos of site progress</p>
          </div>
        </div>

        {/* ... (AI Banner remains same) */}
        <div className="p-3.5 bg-zinc-950 border border-emerald-900/50 rounded-2xl flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <span className="p-1.5 rounded-lg bg-green-800 text-white font-bold">
              AI
            </span>
            <div>
              <span className="font-bold text-white block">Run Computer Vision Detection?</span>
              <span className="text-[11px] text-zinc-400">Detect workers, machinery and road surface progress automatically</span>
            </div>
          </div>
          <button
            type="button"
            onClick={() => navigate(`/supervisor/ai-workflow?projectId=${selectedProjectId}`)}
            className="px-3 py-1.5 bg-green-800 hover:bg-green-700 text-white font-bold rounded-xl text-xs shrink-0 transition"
          >
            Open AI Studio
          </button>
        </div>

        <form onSubmit={handleUpload} className="space-y-4">
          {error && (
            <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-300 text-[11px] font-semibold">
              {error}
            </div>
          )}
          <div>
            <label className="block text-zinc-300 font-semibold mb-1">Select Construction Site</label>
            <select
              value={selectedProjectId}
              onChange={(e) => setSelectedProjectId(e.target.value)}
              className="w-full bg-zinc-950 border border-zinc-800 rounded-xl px-3 py-2.5 text-white"
            >
              {projects.map((p) => (
                <option key={p._id} value={p._id}>{p.name}</option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-zinc-300 font-semibold mb-1">Category</label>
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              className="w-full bg-zinc-950 border border-zinc-800 rounded-xl px-3 py-2.5 text-white"
            >
              <option value="progress">Work Progress</option>
              <option value="material">Materials Received / Stock</option>
              <option value="issue">Issue / Damage / Blockers</option>
              <option value="general">General Site View</option>
            </select>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-zinc-300 font-semibold mb-1">Upload File (Photo/Video)</label>
              <div className="relative group">
                <input
                  type="file"
                  accept="image/*,video/*"
                  onChange={handleFileChange}
                  className="absolute inset-0 w-full h-full opacity-0 cursor-pointer z-10"
                />
                <div className="w-full bg-zinc-950 border-2 border-dashed border-zinc-800 group-hover:border-green-700 rounded-xl px-3 py-6 text-center transition-colors">
                  <Upload className="w-6 h-6 mx-auto mb-2 text-zinc-500 group-hover:text-green-500" />
                  <span className="text-zinc-400 group-hover:text-zinc-200">
                    {file ? file.name : "Tap to Select File"}
                  </span>
                </div>
              </div>
            </div>
            
            <div className="flex flex-col">
              <label className="block text-zinc-300 font-semibold mb-1">Or paste Media URL</label>
              <input
                type="text"
                value={imageUrl}
                onChange={(e) => {
                  setImageUrl(e.target.value);
                  setPreviewUrl(e.target.value);
                  setFile(null);
                }}
                className="w-full bg-zinc-950 border border-zinc-800 rounded-xl px-3 py-2.5 text-white mt-auto"
                placeholder="https://..."
              />
            </div>
          </div>

          {previewUrl && (
            <div className="h-56 rounded-2xl overflow-hidden bg-zinc-950 border border-zinc-800 flex items-center justify-center relative">
              {isVideo ? (
                <div className="relative w-full h-full">
                  <video src={previewUrl} className="w-full h-full object-cover" muted />
                  <div className="absolute inset-0 flex items-center justify-center bg-black/40">
                    <PlayCircle className="w-12 h-12 text-white opacity-80" />
                  </div>
                </div>
              ) : (
                <img src={previewUrl} alt="Preview" className="w-full h-full object-cover" />
              )}
              <div className="absolute top-2 right-2 px-2 py-1 bg-black/60 rounded-lg text-[10px] font-bold uppercase text-white flex items-center gap-1">
                {isVideo ? <PlayCircle className="w-3 h-3" /> : <FileImage className="w-3 h-3" />}
                {isVideo ? "Video" : "Photo"}
              </div>
            </div>
          )}

          <div>
            <label className="block text-zinc-300 font-semibold mb-1">Notes / Description</label>
            <input
              type="text"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className="w-full bg-zinc-950 border border-zinc-800 rounded-xl px-3 py-2.5 text-white"
              placeholder="e.g. Video showing road leveling progress."
            />
          </div>

          <button
            type="submit"
            disabled={loading}
            className="w-full py-3.5 bg-green-800 hover:bg-green-700 text-white font-bold rounded-2xl text-sm shadow-xl shadow-green-900/20 flex items-center justify-center gap-2"
          >
            <Upload className="w-4 h-4" />
            {loading ? "Uploading Large Media..." : uploaded ? "Uploaded Successfully! ✓" : "SAVE SITE MEDIA"}
          </button>
        </form>
      </div>
    </div>
  );
};
