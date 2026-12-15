import React, { useState } from 'react';
import {
  Search,
  Sparkles,
  Globe,
  Bot,
  Play,
  RefreshCw,
  AlertCircle,
  CheckCircle2,
  MapPin,
  Package,
  SlidersHorizontal,
  Square,
} from 'lucide-react';

export const ProspectSearchPanel = ({
  presets = [],
  ollamaStatus,
  scanStatus,
  pendingAiCount = 0,
  onStartDiscovery,
  onStopScan,
  onAnalyzePending,
  onRefreshOllama,
}) => {
  const [selectedPresetId, setSelectedPresetId] = useState('smart_city_si');
  const [productFocus, setProductFocus] = useState(
    'VMS (Video Management Software), AI Surveillance Software, Crowd Analytics, Safe City ICCC'
  );
  const [targetIndustry, setTargetIndustry] = useState(
    'Smart City SPVs, System Integrators & GovTech EPCs'
  );
  const [location, setLocation] = useState('India');
  const [seedUrlsText, setSeedUrlsText] = useState('');
  const [maxCompanies, setMaxCompanies] = useState(25);
  const [includeNews, setIncludeNews] = useState(true);
  const [includeTradeIndia, setIncludeTradeIndia] = useState(true);
  const [includeWikiLists, setIncludeWikiLists] = useState(true);
  const [includeWikiSearch, setIncludeWikiSearch] = useState(true);
  const [includeOsm, setIncludeOsm] = useState(true);
  const [includeGithub, setIncludeGithub] = useState(true);
  const [runOllamaAnalysis, setRunOllamaAnalysis] = useState(true);
  const [selectedModel, setSelectedModel] = useState('');
  const [showAdvanced, setShowAdvanced] = useState(false);

  const isRunning = Boolean(scanStatus?.is_running);

  const handleSelectPreset = (preset) => {
    setSelectedPresetId(preset.id);
    setProductFocus(preset.product_focus);
    setTargetIndustry(preset.target_industry);
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    const seedUrls = seedUrlsText
      .split(/[\n,]+/)
      .map((s) => s.trim())
      .filter(Boolean);

    onStartDiscovery({
      preset_id: selectedPresetId || null,
      product_focus: productFocus.trim(),
      target_industry: targetIndustry.trim(),
      location: location.trim() || 'India',
      seed_urls: seedUrls,
      max_companies: Number(maxCompanies) || 25,
      include_news: includeNews,
      include_tradeindia: includeTradeIndia,
      include_wiki_lists: includeWikiLists,
      include_wiki_search: includeWikiSearch,
      include_osm: includeOsm,
      include_github: includeGithub,
      run_ollama_analysis: runOllamaAnalysis,
      ollama_model: selectedModel || ollamaStatus?.configured_model || undefined,
    });
  };

  const installedModels = ollamaStatus?.installed_models || [];
  const activeModel = selectedModel || ollamaStatus?.configured_model || 'qwen2.5:1.5b';

  return (
    <div className="bg-white rounded-2xl border border-[#E2DEEC] shadow-xs p-4 sm:p-5 space-y-4">
      {/* Header + Ollama Status Badge */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h2 className="text-sm font-bold text-[#1E182B] flex items-center gap-2">
            <Globe className="w-4 h-4 text-[#6B46C1]" />
            <span>Internet Company &amp; Decision-Maker Discovery</span>
          </h2>
          <p className="text-xs text-[#6B6380] mt-0.5">
            External internet discovery (no Tender DB) + website email extraction + Ollama Fit &amp; Cold Email Writer.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold border ${
              ollamaStatus?.available
                ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                : 'bg-amber-50 text-amber-800 border-amber-200'
            }`}
            title={ollamaStatus?.error || `Ollama active at ${ollamaStatus?.base_url}`}
          >
            {ollamaStatus?.available ? (
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
            ) : (
              <AlertCircle className="w-3.5 h-3.5 text-amber-600" />
            )}
            <span>
              {ollamaStatus?.available
                ? `Ollama Online (${activeModel})`
                : 'Ollama Offline (Scrapes will save as Pending AI)'}
            </span>
            <button
              type="button"
              onClick={onRefreshOllama}
              className="ml-1 p-0.5 rounded hover:bg-black/5 cursor-pointer"
              title="Re-check Ollama connection"
            >
              <RefreshCw className="w-3 h-3" />
            </button>
          </div>

          {pendingAiCount > 0 && (
            <button
              type="button"
              disabled={isRunning}
              onClick={() => onAnalyzePending(activeModel, productFocus)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-[#F3EFFB] text-[#553C9A] border border-[#D8BFD8] hover:bg-[#E9E2F8] disabled:opacity-50 cursor-pointer"
            >
              <Bot className="w-3.5 h-3.5" />
              <span>Analyze Pending ({pendingAiCount})</span>
            </button>
          )}
        </div>
      </div>

      {/* BitVivid Presets */}
      {presets.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {presets.map((preset) => {
            const active = selectedPresetId === preset.id;
            return (
              <button
                key={preset.id}
                type="button"
                onClick={() => handleSelectPreset(preset)}
                className={`px-3 py-1.5 rounded-xl text-xs font-semibold transition border cursor-pointer ${
                  active
                    ? 'bg-[#6B46C1] text-white border-[#6B46C1] shadow-xs'
                    : 'bg-[#FAF9FD] text-[#4A4260] border-[#E2DEEC] hover:border-[#B794F4]'
                }`}
                title={preset.description}
              >
                {preset.label}
              </button>
            );
          })}
        </div>
      )}

      {/* Search Form */}
      <form onSubmit={handleSubmit} className="space-y-3">
        <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
          <div className="md:col-span-4">
            <label className="block text-[11px] font-semibold text-[#5B5370] mb-1">
              Product / Solution We Are Selling
            </label>
            <div className="relative">
              <Package className="w-3.5 h-3.5 text-[#8C82A0] absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={productFocus}
                onChange={(e) => setProductFocus(e.target.value)}
                className="w-full pl-8 pr-3 py-2 text-xs rounded-xl border border-[#E2DEEC] bg-[#FAF9FD] focus:bg-white focus:outline-none focus:border-[#6B46C1]"
                placeholder="e.g. ANPR, ITMS, AI video analytics"
              />
            </div>
          </div>

          <div className="md:col-span-4">
            <label className="block text-[11px] font-semibold text-[#5B5370] mb-1">
              Target Industry / Buyer Profile
            </label>
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-[#8C82A0] absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={targetIndustry}
                onChange={(e) => setTargetIndustry(e.target.value)}
                className="w-full pl-8 pr-3 py-2 text-xs rounded-xl border border-[#E2DEEC] bg-[#FAF9FD] focus:bg-white focus:outline-none focus:border-[#6B46C1]"
                placeholder="e.g. Smart City System Integrators, Ports"
              />
            </div>
          </div>

          <div className="md:col-span-2">
            <label className="block text-[11px] font-semibold text-[#5B5370] mb-1">
              Location
            </label>
            <div className="relative">
              <MapPin className="w-3.5 h-3.5 text-[#8C82A0] absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={location}
                onChange={(e) => setLocation(e.target.value)}
                className="w-full pl-8 pr-3 py-2 text-xs rounded-xl border border-[#E2DEEC] bg-[#FAF9FD] focus:bg-white focus:outline-none focus:border-[#6B46C1]"
                placeholder="India / Pune / Delhi"
              />
            </div>
          </div>

          <div className="md:col-span-2 flex items-end gap-2">
            {isRunning ? (
              <button
                type="button"
                onClick={onStopScan}
                className="w-full inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-xl text-xs font-bold bg-rose-600 hover:bg-rose-700 text-white shadow-sm cursor-pointer"
                title="Stop active scan"
              >
                <Square className="w-3.5 h-3.5 fill-current" />
                <span>Stop Scan</span>
              </button>
            ) : (
              <button
                type="submit"
                className="w-full inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-xl text-xs font-bold bg-[#6B46C1] hover:bg-[#553C9A] text-white shadow-sm cursor-pointer"
              >
                <Play className="w-3.5 h-3.5" />
                <span>Find Companies</span>
              </button>
            )}
          </div>
        </div>

        {/* External Source Toggles */}
        <div className="flex flex-wrap items-center gap-2 pt-1 text-[11px]">
          <span className="font-bold text-[#5B5370]">Sources:</span>
          {[
            { label: 'Project & Contract News', checked: includeNews, set: setIncludeNews },
            { label: 'TradeIndia B2B', checked: includeTradeIndia, set: setIncludeTradeIndia },
            { label: 'Wikipedia Directories', checked: includeWikiLists, set: setIncludeWikiLists },
            { label: 'Wikipedia + Wikidata', checked: includeWikiSearch, set: setIncludeWikiSearch },
            { label: 'OpenStreetMap Facilities', checked: includeOsm, set: setIncludeOsm },
            { label: 'GitHub Tech Orgs', checked: includeGithub, set: setIncludeGithub },
          ].map((src) => (
            <label
              key={src.label}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border cursor-pointer transition ${
                src.checked
                  ? 'bg-[#F3EFFB] border-[#D8BFD8] text-[#553C9A] font-semibold'
                  : 'bg-[#FAF9FD] border-[#E2DEEC] text-[#8C82A0]'
              }`}
            >
              <input
                type="checkbox"
                checked={src.checked}
                onChange={(e) => src.set(e.target.checked)}
                className="rounded border-[#D8BFD8] text-[#6B46C1] w-3 h-3"
              />
              <span>{src.label}</span>
            </label>
          ))}
        </div>

        {/* Advanced Toggle */}
        <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
          <button
            type="button"
            onClick={() => setShowAdvanced((v) => !v)}
            className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-[#6B46C1] hover:underline cursor-pointer"
          >
            <SlidersHorizontal className="w-3 h-3" />
            <span>{showAdvanced ? 'Hide Seed URLs & Ollama Options' : 'Seed URLs, Scan Limit & Ollama Model'}</span>
          </button>

          <label className="inline-flex items-center gap-2 text-xs text-[#4A4260] cursor-pointer">
            <input
              type="checkbox"
              checked={runOllamaAnalysis}
              onChange={(e) => setRunOllamaAnalysis(e.target.checked)}
              className="rounded border-[#D8BFD8] text-[#6B46C1] focus:ring-[#6B46C1]"
            />
            <Sparkles className="w-3.5 h-3.5 text-[#6B46C1]" />
            <span>Run Ollama Fit &amp; Pitch Analysis</span>
          </label>
        </div>

        {showAdvanced && (
          <div className="grid grid-cols-1 md:grid-cols-12 gap-3 pt-2 border-t border-[#EFEBF7]">
            <div className="md:col-span-6">
              <label className="block text-[11px] font-semibold text-[#5B5370] mb-1">
                Optional Seed Company URLs / Domains (comma or newline separated)
              </label>
              <textarea
                rows={2}
                value={seedUrlsText}
                onChange={(e) => setSeedUrlsText(e.target.value)}
                className="w-full px-3 py-2 text-xs rounded-xl border border-[#E2DEEC] bg-[#FAF9FD] focus:bg-white focus:outline-none focus:border-[#6B46C1]"
                placeholder="https://example-integrator.in, acmelogistics.com"
              />
            </div>

            <div className="md:col-span-3">
              <label className="block text-[11px] font-semibold text-[#5B5370] mb-1">
                Max Companies per Run
              </label>
              <select
                value={maxCompanies}
                onChange={(e) => setMaxCompanies(Number(e.target.value))}
                className="w-full px-3 py-2 text-xs rounded-xl border border-[#E2DEEC] bg-[#FAF9FD] focus:outline-none focus:border-[#6B46C1]"
              >
                <option value={15}>15 companies</option>
                <option value={25}>25 companies</option>
                <option value={40}>40 companies</option>
                <option value={60}>60 companies</option>
              </select>
            </div>

            <div className="md:col-span-3">
              <label className="block text-[11px] font-semibold text-[#5B5370] mb-1">
                Ollama Model
              </label>
              {installedModels.length > 0 ? (
                <select
                  value={activeModel}
                  onChange={(e) => setSelectedModel(e.target.value)}
                  className="w-full px-3 py-2 text-xs rounded-xl border border-[#E2DEEC] bg-[#FAF9FD] focus:outline-none focus:border-[#6B46C1]"
                >
                  {installedModels.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  type="text"
                  value={activeModel}
                  onChange={(e) => setSelectedModel(e.target.value)}
                  className="w-full px-3 py-2 text-xs rounded-xl border border-[#E2DEEC] bg-[#FAF9FD] focus:outline-none focus:border-[#6B46C1]"
                  placeholder="qwen2.5:1.5b"
                />
              )}
            </div>
          </div>
        )}
      </form>

      {/* Live Progress Bar */}
      {(isRunning || (scanStatus?.progress > 0 && scanStatus?.progress < 100)) && (
        <div className="bg-[#FAF9FD] rounded-xl border border-[#E2DEEC] p-3 space-y-2">
          <div className="flex items-center justify-between text-xs">
            <span className="font-semibold text-[#1E182B]">
              {scanStatus?.stage || 'Running...'}
              {scanStatus?.current_company ? ` (${scanStatus.current_company})` : ''}
            </span>
            <span className="font-mono text-[#553C9A] font-bold">
              {scanStatus?.processed || 0}/{scanStatus?.target || 0} • {scanStatus?.emails_found || 0} emails
            </span>
          </div>
          <div className="w-full h-2 bg-[#E2DEEC] rounded-full overflow-hidden">
            <div
              className="h-full bg-[#6B46C1] transition-all duration-300"
              style={{ width: `${scanStatus?.progress || 5}%` }}
            />
          </div>
        </div>
      )}
    </div>
  );
};
