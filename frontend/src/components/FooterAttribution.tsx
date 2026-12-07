import React from "react";

interface FooterAttributionProps {
  tileBackend?: string;
  offlineMode?: boolean;
}

export const FooterAttribution: React.FC<FooterAttributionProps> = ({
  tileBackend = "postgis_st_asmvt",
  offlineMode = true,
}) => {
  return (
    <footer className="h-7 shrink-0 border-t border-slate-800/90 bg-[#050810] px-3 text-[11px] text-slate-400 flex items-center justify-between gap-4 select-none">
      <div className="flex items-center gap-3 truncate">
        <span className="text-slate-300 font-medium">© OpenStreetMap contributors</span>
        <span className="text-slate-600">|</span>
        <span>DEM: Copernicus GLO-30 / NASA SRTM 30m</span>
        <span className="text-slate-600">|</span>
        <span>Weather: Open-Meteo (CC BY 4.0)</span>
        <span className="text-slate-600 hidden md:inline">|</span>
        <span className="text-amber-300/90 hidden md:inline">
          Synthetic inputs: river, traffic GPS, power load, drains, feeders, dengue
        </span>
      </div>
      <div className="flex items-center gap-2 shrink-0 font-mono text-[10px]">
        <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-sky-300">
          TILES: {tileBackend}
        </span>
        {offlineMode && (
          <span className="px-1.5 py-0.5 rounded bg-emerald-950/80 border border-emerald-700/60 text-emerald-300">
            OFFLINE-READY
          </span>
        )}
      </div>
    </footer>
  );
};
