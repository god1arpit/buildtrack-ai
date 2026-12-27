import React, { useState, useEffect } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import api, { measureRoadUnderConstruction, resolveMediaUrl } from "../../api/api";
import { compressImageForUpload } from "../../utils/imageCompressor";
import {
  UploadCloud,
  CheckCircle2,
  AlertTriangle,
  RefreshCw,
  Sparkles,
  MapPin,
  Ruler,
  Compass
} from "lucide-react";

export const SupervisorAIWorkflow = () => {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const [projects, setProjects] = useState([]);
  const [selectedProjectId, setSelectedProjectId] = useState(searchParams.get("projectId") || "");
  const [selectedFile, setSelectedFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState(null);
  const [knownRoadWidth, setKnownRoadWidth] = useState(7.0);
  const [roadBoundaryMode, setRoadBoundaryMode] = useState("strict");

  const [analyzing, setAnalyzing] = useState(false);
  const [cvResult, setCvResult] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    const fetchProjects = async () => {
      try {
        const res = await api.get("/projects");
        const list = res.data || [];
        setProjects(list);
        if (!selectedProjectId && list.length > 0) setSelectedProjectId(list[0]._id);
      } catch (e) {
        console.error(e);
      }
    };
    fetchProjects();
  }, []);

  const handleRunInference = async (fileToAnalyze) => {
    if (!fileToAnalyze) return;
    try {
      setAnalyzing(true);
      setError(null);
      const file = await compressImageForUpload(fileToAnalyze);
      const formData = new FormData();
      formData.append("file", file);
      formData.append("known_road_width_m", (knownRoadWidth || 7.0).toString());
      formData.append("road_threshold", roadBoundaryMode === "strict" ? "0.68" : "0.58");

      const result = await measureRoadUnderConstruction(formData);
      setCvResult(result);
    } catch (err) {
      setError("AI analysis failed. Please use a clearer photo.");
    } finally {
      setAnalyzing(false);
    }
  };

  const activeProject = projects.find(p => p._id === selectedProjectId) || projects[0] || {};

  return (
    <div className="max-w-xl mx-auto pb-20 space-y-8 px-4">
      {/* 1. Minimal Header */}
      <header className="flex items-center justify-between">
        <div className="flex flex-col">
          <h1 className="text-xl font-black text-white flex items-center gap-2">
            <Sparkles className="w-5 h-5 text-emerald-400" />
            AI Scanner
          </h1>
          <div className="flex items-center gap-1.5 text-[10px] text-zinc-500 font-bold uppercase tracking-widest mt-1">
             <MapPin className="w-3 h-3" />
             {activeProject.name || "Site"}
          </div>
        </div>

        {projects.length > 1 && (
          <select
            value={selectedProjectId}
            onChange={(e) => setSelectedProjectId(e.target.value)}
            className="bg-zinc-900 border border-zinc-800 rounded-xl px-3 py-1.5 text-[10px] font-bold text-zinc-400 outline-none"
          >
            {projects.map((p) => (
              <option key={p._id} value={p._id}>{p.name}</option>
            ))}
          </select>
        )}
      </header>

      {/* 2. Upload/Scan Area */}
      <div className="bg-zinc-900 rounded-[2.5rem] p-4 border border-zinc-800 shadow-2xl space-y-4">
        <label className="relative overflow-hidden flex flex-col items-center justify-center py-24 border-2 border-dashed border-zinc-800 rounded-[2rem] cursor-pointer hover:border-zinc-600 transition hover:bg-zinc-800/20 group">
          {cvResult ? (
             <img src={resolveMediaUrl(cvResult.processed_image_url)} className="absolute inset-0 w-full h-full object-contain" alt="Result" />
          ) : previewUrl ? (
             <img src={previewUrl} className="absolute inset-0 w-full h-full object-contain opacity-50" alt="Preview" />
          ) : (
             <UploadCloud className="w-12 h-12 text-zinc-700 group-hover:text-zinc-500 transition mb-3" />
          )}

          <div className="relative z-10 text-center bg-zinc-900/60 backdrop-blur-sm px-4 py-2 rounded-2xl">
            <span className="text-sm font-black text-white tracking-tight">
              {analyzing ? "Analyzing Road..." : cvResult ? "Scan Finished" : "Upload Site Footage"}
            </span>
            {!cvResult && <p className="text-[10px] text-zinc-300 font-bold uppercase mt-1">Tap to capture or select</p>}
          </div>

          <input type="file" className="hidden" accept="image/*,video/*" onChange={(e) => {
             const f = e.target.files[0];
             if (f) {
                setPreviewUrl(URL.createObjectURL(f));
                handleRunInference(f);
             }
          }} />
        </label>

        {/* Minimal Controls */}
        <div className="grid grid-cols-2 gap-3 px-2">
          <div className="bg-zinc-950 border border-zinc-800 rounded-2xl p-3 flex items-center gap-3">
             <Ruler className="w-4 h-4 text-zinc-600" />
             <input
                type="number"
                className="bg-transparent text-xs font-bold text-white w-full outline-none"
                value={knownRoadWidth}
                onChange={(e) => setKnownRoadWidth(e.target.value)}
                placeholder="Width (m)"
             />
          </div>
          <button
            onClick={() => setRoadBoundaryMode(roadBoundaryMode === "strict" ? "standard" : "strict")}
            className={`rounded-2xl p-3 text-[10px] font-black uppercase tracking-widest transition border ${
              roadBoundaryMode === "strict" ? "bg-emerald-500/10 border-emerald-500/20 text-emerald-500" : "bg-zinc-950 border-zinc-800 text-zinc-500"
            }`}
          >
            {roadBoundaryMode === "strict" ? "Strict Pavement" : "Standard"}
          </button>
        </div>
      </div>

      {/* 3. Results Section */}
      {cvResult && (
        <div className="space-y-4 animate-in fade-in slide-in-from-bottom-4 duration-500">
          <div className="grid grid-cols-2 gap-4">
            <div className="bg-zinc-900 p-6 rounded-[2rem] border border-zinc-800 shadow-xl relative overflow-hidden group">
              <span className="text-[10px] font-black text-zinc-500 uppercase tracking-widest">Road Length</span>
              <div className="text-3xl font-black text-white mt-1 font-mono">
                {cvResult.measurements?.total_length_m || 0}<span className="text-sm ml-1 text-zinc-600">m</span>
              </div>
              <Compass className="absolute -bottom-2 -right-2 w-12 h-12 text-zinc-800 opacity-20" />
            </div>

            <div className="bg-emerald-500 p-6 rounded-[2rem] shadow-xl shadow-emerald-900/20">
              <span className="text-[10px] font-black text-emerald-900 uppercase tracking-widest">Paved Progress</span>
              <div className="text-3xl font-black text-white mt-1 font-mono">
                {cvResult.measurements?.completed_pct || 0}<span className="text-sm ml-0.5">%</span>
              </div>
            </div>
          </div>

          <button
            onClick={() => navigate("/supervisor")}
            className="w-full py-4 bg-zinc-100 hover:bg-white text-zinc-900 font-black rounded-[2rem] text-xs flex items-center justify-center gap-2 transition shadow-xl"
          >
            <CheckCircle2 className="w-4 h-4" />
            Sync to Site Update
          </button>
        </div>
      )}

      {error && (
        <div className="flex items-center gap-2 text-rose-500 text-[10px] font-black uppercase tracking-widest bg-rose-500/10 p-4 rounded-2xl border border-rose-500/20">
          <AlertTriangle className="w-4 h-4" />
          {error}
        </div>
      )}
    </div>
  );
};
