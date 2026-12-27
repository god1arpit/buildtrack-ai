import React, { useState, useEffect } from "react";
import { Link } from "react-router-dom";
import api, {
  fetchAIDashboard,
  measureRoadUnderConstruction,
  resolveMediaUrl,
} from "../../api/api";
import { compressImageForUpload } from "../../utils/imageCompressor";
import {
  UploadCloud,
  RefreshCw,
  Sparkles,
  Ruler,
  AlertCircle,
  MapPin,
  Compass
} from "lucide-react";

export const BuilderAIWorkflow = () => {
  const [projects, setProjects] = useState([]);
  const [selectedProjectId, setSelectedProjectId] = useState("default");
  const [dashboardData, setDashboardData] = useState(null);
  const [loading, setLoading] = useState(true);

  const [knownRoadWidth, setKnownRoadWidth] = useState(7.0);
  const [roadBoundaryMode, setRoadBoundaryMode] = useState("strict");
  const [isProcessing, setIsProcessing] = useState(false);
  const [measureResult, setMeasureResult] = useState(null);
  const [measureError, setMeasureError] = useState(null);

  const loadData = async (projId) => {
    try {
      setLoading(true);
      const [dash, pList] = await Promise.all([
        fetchAIDashboard(projId || selectedProjectId),
        api.get("/projects").catch(() => ({ data: [] }))
      ]);
      setDashboardData(dash);
      if (pList.data?.length > 0) setProjects(pList.data);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData(selectedProjectId);
  }, [selectedProjectId]);

  const handleRunMeasurement = async (file) => {
    if (!file) return;
    try {
      setIsProcessing(true);
      setMeasureError(null);
      const compressed = await compressImageForUpload(file);
      const formData = new FormData();
      formData.append("file", compressed);
      formData.append("known_road_width_m", knownRoadWidth || 7.0);
      formData.append("road_threshold", roadBoundaryMode === "strict" ? "0.68" : "0.58");
      formData.append("project_id", selectedProjectId || "default");

      const res = await measureRoadUnderConstruction(formData);
      setMeasureResult(res);
    } catch (err) {
      setMeasureError("AI scan failed. Please try a clearer photo.");
    } finally {
      setIsProcessing(false);
    }
  };

  if (loading && !dashboardData) {
    return (
      <div className="flex flex-col items-center justify-center min-h-[60vh] space-y-4">
        <RefreshCw className="w-8 h-8 text-zinc-600 animate-spin" />
        <p className="text-sm font-bold text-zinc-500">Initializing Vision Engine...</p>
      </div>
    );
  }

  const project = dashboardData?.project || {};

  return (
    <div className="max-w-xl mx-auto pb-20 space-y-8 px-4">
      {/* 1. Header */}
      <header className="flex items-center justify-between">
        <div className="flex flex-col">
          <h1 className="text-xl font-black text-white flex items-center gap-2">
            <Sparkles className="w-5 h-5 text-emerald-400" />
            AI Vision
          </h1>
          <div className="flex items-center gap-1.5 text-[10px] text-zinc-500 font-bold uppercase tracking-widest mt-1">
             <MapPin className="w-3 h-3" />
             {project.name}
          </div>
        </div>

        {projects.length > 0 && (
          <select
            value={selectedProjectId}
            onChange={(e) => setSelectedProjectId(e.target.value)}
            className="bg-zinc-900 border border-zinc-800 rounded-xl px-3 py-1.5 text-[10px] font-bold text-zinc-400 focus:outline-none"
          >
            <option value="default">NH-44</option>
            {projects.map((p) => (
              <option key={p._id} value={p._id}>{p.name}</option>
            ))}
          </select>
        )}
      </header>

      {/* 2. Main Scan Area */}
      <div className="bg-zinc-900 rounded-[2.5rem] p-4 border border-zinc-800 shadow-2xl space-y-4">
        <label className="relative overflow-hidden flex flex-col items-center justify-center py-20 border-2 border-dashed border-zinc-800 rounded-[2rem] cursor-pointer hover:border-zinc-600 transition hover:bg-zinc-800/20 group">
          {measureResult ? (
             <img src={resolveMediaUrl(measureResult.processed_image_url)} className="absolute inset-0 w-full h-full object-contain" alt="Scan Result" />
          ) : (
             <UploadCloud className="w-12 h-12 text-zinc-700 group-hover:text-zinc-500 transition mb-3" />
          )}

          <div className="relative z-10 text-center bg-zinc-900/60 backdrop-blur-sm px-4 py-2 rounded-2xl">
            <span className="text-sm font-black text-white tracking-tight">
              {isProcessing ? "Analyzing..." : measureResult ? "Scan Complete" : "Tap to Scan Road"}
            </span>
            {!measureResult && <p className="text-[10px] text-zinc-300 font-bold uppercase mt-1">Upload site footage</p>}
          </div>

          <input type="file" className="hidden" onChange={(e) => handleRunMeasurement(e.target.files[0])} />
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
            {roadBoundaryMode === "strict" ? "Strict Mode" : "Standard"}
          </button>
        </div>
      </div>

      {/* 3. Results Section */}
      {measureResult && (
        <div className="grid grid-cols-2 gap-4">
          <div className="bg-zinc-900 p-6 rounded-[2rem] border border-zinc-800 shadow-xl relative overflow-hidden group">
            <span className="text-[10px] font-black text-zinc-500 uppercase tracking-widest">Visible Length</span>
            <div className="text-3xl font-black text-white mt-1 font-mono">
              {measureResult.measurements.total_length_m}<span className="text-sm ml-1 text-zinc-600">m</span>
            </div>
            <Compass className="absolute -bottom-2 -right-2 w-12 h-12 text-zinc-800 opacity-20" />
          </div>

          <div className="bg-emerald-500 p-6 rounded-[2rem] shadow-xl shadow-emerald-900/20">
            <span className="text-[10px] font-black text-emerald-900 uppercase tracking-widest">Paved Progress</span>
            <div className="text-3xl font-black text-white mt-1 font-mono">
              {measureResult.measurements.completed_pct}<span className="text-sm ml-0.5">%</span>
            </div>
          </div>
        </div>
      )}

      {measureError && (
        <div className="flex items-center gap-2 text-rose-500 text-[10px] font-black uppercase tracking-widest bg-rose-500/10 p-4 rounded-2xl border border-rose-500/20">
          <AlertCircle className="w-4 h-4" />
          {measureError}
        </div>
      )}
    </div>
  );
};
