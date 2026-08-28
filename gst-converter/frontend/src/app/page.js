"use client";

import { useState } from "react";
import { UserButton } from "@clerk/nextjs";

export default function Home() {
  const [files, setFiles] = useState([]);
  const [loading, setLoading] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [previewData, setPreviewData] = useState(null);
  const [error, setError] = useState(null);

  const handleFileChange = (e) => {
    if (e.target.files && e.target.files.length > 0) {
      setFiles(Array.from(e.target.files));
      setPreviewData(null);
      setError(null);
    }
  };

  const handleGeneratePreview = async () => {
    if (files.length === 0) return;
    setLoading(true);
    setError(null);

    const formData = new FormData();
    // Append all selected files to the "files" array for the backend
    files.forEach(file => {
      formData.append("files", file);
    });

    try {
      // Pointing to your live Render cloud server
      const response = await fetch("https://gst-api-backend.onrender.com/api/preview", {
        method: "POST",
        body: formData,
      });

      const data = await response.json();

      if (data.success) {
        setPreviewData(data);
      } else {
        setError(data.message || "Failed to process PDFs.");
      }
    } catch (err) {
      setError("Cannot connect to the cloud engine. Please ensure the Render backend is active.");
    } finally {
      setLoading(false);
    }
  };

  const handleDownloadExcel = async () => {
    if (files.length === 0) return;
    setDownloading(true);

    const formData = new FormData();
    files.forEach(file => {
      formData.append("files", file);
    });

    try {
      // Pointing to your live Render cloud server
      const response = await fetch("https://gst-api-backend.onrender.com/api/convert", {
        method: "POST",
        body: formData,
      });

      if (!response.ok) throw new Error("Download failed");

      const blob = await response.blob();
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = files.length > 1 ? "Batch_Export_extracted.xlsx" : files[0].name.replace(".pdf", "_extracted.xlsx");
      document.body.appendChild(link);
      link.click();
      link.remove();
    } catch (err) {
      setError("Failed to download Excel file.");
    } finally {
      setDownloading(false);
    }
  };

  return (
    <div className="min-h-screen bg-neutral-950 text-neutral-100 flex flex-col selection:bg-neutral-800">
      {/* Top Navigation Header */}
      <header className="border-b border-neutral-800 bg-neutral-900/50 backdrop-blur-md sticky top-0 z-50">
        <div className="max-w-6xl mx-auto px-6 h-16 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="h-8 w-8 rounded-lg bg-neutral-100 text-neutral-950 flex items-center justify-center font-bold text-sm tracking-tight">
              GST
            </div>
            <span className="font-semibold text-sm tracking-wide text-neutral-200">
              Invoice Extractor Engine <span className="ml-2 text-xs text-neutral-500 font-mono">PRO</span>
            </span>
          </div>
          <div className="flex items-center gap-4">
            <span className="hidden sm:inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-emerald-950 text-emerald-400 border border-emerald-800/60">
              ● API Online (Cloud)
            </span>
            <div className="pl-2 border-l border-neutral-800">
              <UserButton 
                appearance={{
                  elements: {
                    userButtonAvatarBox: "w-8 h-8 rounded-full border border-neutral-700 hover:scale-105 transition-transform"
                  }
                }}
              />
            </div>
          </div>
        </div>
      </header>

      {/* Main Container */}
      <main className="flex-1 max-w-6xl w-full mx-auto px-6 py-12">
        <div className="max-w-2xl mx-auto text-center mb-10">
          <h1 className="text-3xl sm:text-4xl font-semibold tracking-tight text-white mb-3">
            Batch Extract GST Tables
          </h1>
          <p className="text-sm sm:text-base text-neutral-400 font-light">
            Upload multiple invoices. We will merge them, run math validation, and export to Excel.
          </p>
        </div>

        {/* Upload Card */}
        <div className="max-w-2xl mx-auto bg-neutral-900 border border-neutral-800 rounded-2xl p-8 shadow-2xl">
          <div className="border border-dashed border-neutral-700 hover:border-neutral-500 rounded-xl p-8 bg-neutral-950/40 text-center transition-colors group">
            <input
              type="file"
              accept=".pdf"
              multiple
              onChange={handleFileChange}
              className="hidden"
              id="file-upload"
            />
            <label
              htmlFor="file-upload"
              className="cursor-pointer inline-flex items-center gap-2 bg-neutral-100 hover:bg-white text-neutral-950 font-medium text-sm py-2.5 px-5 rounded-lg transition-all shadow-sm active:scale-95"
            >
              Select Invoice PDFs
            </label>
            
            <div className="mt-4">
              {files.length > 0 ? (
                <div className="flex flex-wrap justify-center gap-2 mt-4">
                  {files.map((f, i) => (
                    <span key={i} className="px-3 py-1 bg-neutral-800 text-neutral-300 rounded-md font-mono text-xs border border-neutral-700">
                      {f.name}
                    </span>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-neutral-500 font-normal">or drag and drop your documents here</p>
              )}
            </div>
          </div>

          <button
            onClick={handleGeneratePreview}
            disabled={files.length === 0 || loading}
            className="mt-6 w-full bg-neutral-100 hover:bg-white text-neutral-950 font-medium text-sm py-3 rounded-lg transition-all disabled:opacity-30 disabled:cursor-not-allowed active:scale-[0.99]"
          >
            {loading ? "Processing Documents..." : `Generate Smart Preview (${files.length} files)`}
          </button>

          {error && (
            <div className="mt-4 p-3 rounded-lg bg-red-950/40 border border-red-900/50 text-red-400 text-xs text-center font-normal">
              {error}
            </div>
          )}
        </div>

        {/* Preview Table Card */}
        {previewData && (
          <div className="mt-10 bg-neutral-900 border border-neutral-800 rounded-2xl p-6 shadow-2xl">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6 pb-4 border-b border-neutral-800">
              <div>
                <h2 className="text-lg font-medium text-white tracking-tight">Validation Preview</h2>
                <p className="text-xs text-neutral-400 mt-0.5 font-mono">
                  {previewData.total_rows} total rows extracted across {files.length} documents
                </p>
              </div>
              <button
                onClick={handleDownloadExcel}
                disabled={downloading}
                className="inline-flex items-center justify-center gap-2 bg-emerald-500 hover:bg-emerald-400 text-neutral-950 font-semibold text-xs py-2.5 px-5 rounded-lg transition-all disabled:opacity-50"
              >
                {downloading ? "Building Master Spreadsheet..." : "Download Full Excel (.xlsx)"}
              </button>
            </div>

            <div className="overflow-x-auto rounded-lg border border-neutral-800 bg-neutral-950/60">
              <table className="min-w-full text-left text-xs whitespace-nowrap">
                <thead className="bg-neutral-900/80 text-neutral-400 border-b border-neutral-800 uppercase tracking-wider font-mono">
                  <tr>
                    {previewData.columns.map((col, idx) => (
                      <th key={idx} className="px-4 py-3 font-medium">
                        {col || `Col ${idx + 1}`}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-neutral-800/60 text-neutral-300 font-mono">
                  {previewData.preview.map((row, rowIndex) => (
                    <tr key={rowIndex} className="hover:bg-neutral-900/40 transition-colors">
                      {previewData.columns.map((col, colIndex) => {
                        let cellContent = row[col];
                        let extraClass = "";
                        
                        // Smart validation styling
                        if (col === "Smart_Validation") {
                          if (String(cellContent).includes("✅")) extraClass = "text-emerald-400 bg-emerald-950/20 font-semibold";
                          else if (String(cellContent).includes("❌")) extraClass = "text-red-400 bg-red-950/20 font-semibold";
                          else extraClass = "text-amber-400 bg-amber-950/20";
                        }
                        
                        // Source file styling
                        if (col === "Source_File") extraClass = "text-blue-400 font-semibold";

                        return (
                          <td key={colIndex} className={`px-4 py-3 ${extraClass}`}>
                            {cellContent}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}