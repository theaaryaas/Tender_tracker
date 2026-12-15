import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  Crosshair,
  Building2,
  Mail,
  Sparkles,
  Flame,
  Search,
  Download,
  ExternalLink,
  ChevronLeft,
  ChevronRight,
  Clock,
  RefreshCw,
} from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { targetCompanyApi } from '../../utils/api';
import { ProspectSearchPanel } from './ProspectSearchPanel';
import { TargetCompanyDrawer } from './TargetCompanyDrawer';

export const TargetCompanyView = () => {
  const { showNotification } = useApp();

  const [presets, setPresets] = useState([]);
  const [ollamaStatus, setOllamaStatus] = useState(null);
  const [scanStatus, setScanStatus] = useState(null);

  const [companies, setCompanies] = useState([]);
  const [stats, setStats] = useState({
    total_companies: 0,
    with_emails: 0,
    high_fit: 0,
    pending_ai: 0,
    in_crm: 0,
    total_people: 0,
  });
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [limit, setLimit] = useState(25);
  const [pages, setPages] = useState(1);
  const [loading, setLoading] = useState(false);

  // Filters
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [sectorFilter, setSectorFilter] = useState('all');
  const [analysisFilter, setAnalysisFilter] = useState('all');
  const [sortBy, setSortBy] = useState('created_at');
  const [hasEmailOnly, setHasEmailOnly] = useState(false);
  const [includeRejected, setIncludeRejected] = useState(false);

  // Selected drawer company
  const [selectedCompany, setSelectedCompany] = useState(null);
  const pollRef = useRef(null);
  const lastProcessedRef = useRef(0);

  const loadPresets = useCallback(async () => {
    try {
      const res = await targetCompanyApi.getPresets();
      setPresets(res.data.presets || []);
      setOllamaStatus(res.data.ollama || null);
    } catch (err) {
      console.error('Failed to load prospecting presets:', err);
    }
  }, []);

  const fetchCompanies = useCallback(async () => {
    setLoading(true);
    try {
      const res = await targetCompanyApi.getCompanies({
        page,
        limit,
        search: search.trim() || undefined,
        status: statusFilter !== 'all' ? statusFilter : undefined,
        sector: sectorFilter !== 'all' ? sectorFilter : undefined,
        analysis_status: analysisFilter !== 'all' ? analysisFilter : undefined,
        sort_by: sortBy,
        has_email_only: hasEmailOnly || undefined,
        include_rejected: includeRejected || undefined,
      });
      setCompanies(res.data.items || []);
      setTotal(res.data.total || 0);
      setPages(res.data.pages || 1);
      if (res.data.stats) setStats(res.data.stats);
    } catch (err) {
      console.error('Failed to load target companies:', err);
      showNotification('Failed to load target companies', 'error');
    } finally {
      setLoading(false);
    }
  }, [page, limit, search, statusFilter, sectorFilter, analysisFilter, sortBy, hasEmailOnly, includeRejected, showNotification]);

  const pollStatus = useCallback(() => {
    if (pollRef.current) clearInterval(pollRef.current);
    pollRef.current = setInterval(async () => {
      try {
        const res = await targetCompanyApi.getStatus();
        setScanStatus(res.data);
        if (res.data.processed > lastProcessedRef.current) {
          lastProcessedRef.current = res.data.processed;
          fetchCompanies();
        }
        if (!res.data.is_running) {
          clearInterval(pollRef.current);
          pollRef.current = null;
          lastProcessedRef.current = 0;
          fetchCompanies();
          loadPresets();
          if (res.data.error) {
            showNotification(res.data.error, 'error');
          } else {
            showNotification(res.data.stage || 'Target company scan finished', 'success');
          }
        }
      } catch {
        clearInterval(pollRef.current);
        pollRef.current = null;
      }
    }, 1500);
  }, [fetchCompanies, loadPresets, showNotification]);

  useEffect(() => {
    loadPresets();
    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, [loadPresets]);

  useEffect(() => {
    const timer = setTimeout(() => {
      fetchCompanies();
    }, 220);
    return () => clearTimeout(timer);
  }, [fetchCompanies]);

  const handleStartDiscovery = async (payload) => {
    try {
      await targetCompanyApi.discover(payload);
      setScanStatus({ is_running: true, progress: 5, stage: 'Starting discovery...' });
      pollStatus();
    } catch (err) {
      showNotification(err.response?.data?.detail || 'Failed to start discovery', 'error');
    }
  };

  const handleStopScan = async () => {
    try {
      const res = await targetCompanyApi.stopScan();
      if (pollRef.current) {
        clearInterval(pollRef.current);
        pollRef.current = null;
      }
      lastProcessedRef.current = 0;
      setScanStatus(res.data);
      fetchCompanies();
      showNotification('Scan stopped', 'info');
    } catch (err) {
      showNotification(err.response?.data?.detail || 'Failed to stop scan', 'error');
    }
  };

  const handleAnalyzePending = async (model, productFocus) => {
    try {
      await targetCompanyApi.analyzePending({ ollama_model: model, product_focus: productFocus });
      setScanStatus({ is_running: true, progress: 5, stage: 'Starting Ollama analysis...' });
      pollStatus();
    } catch (err) {
      showNotification(err.response?.data?.detail || 'Failed to start Ollama analysis', 'error');
    }
  };

  const handleAnalyzeCompany = async (companyId) => {
    try {
      const res = await targetCompanyApi.analyzeCompany(companyId, {
        ollama_model: ollamaStatus?.configured_model,
      });
      setSelectedCompany(res.data);
      fetchCompanies();
      showNotification('Ollama fit analysis updated', 'success');
    } catch (err) {
      showNotification(err.response?.data?.detail || 'Ollama analysis failed', 'error');
    }
  };

  const handleUpdateCompany = async (companyId, data) => {
    try {
      const res = await targetCompanyApi.updateCompany(companyId, data);
      setSelectedCompany(res.data);
      fetchCompanies();
      showNotification('Company updated', 'success');
    } catch (err) {
      showNotification(err.response?.data?.detail || 'Failed to update company', 'error');
    }
  };

  const handleAddPerson = async (companyId, personData) => {
    try {
      await targetCompanyApi.addPerson(companyId, personData);
      const refreshed = await targetCompanyApi.getCompany(companyId);
      setSelectedCompany(refreshed.data);
      fetchCompanies();
      showNotification('Contact added', 'success');
    } catch (err) {
      showNotification(err.response?.data?.detail || 'Failed to add contact', 'error');
    }
  };

  const handlePushToCrm = async (companyId, personId) => {
    try {
      const res = await targetCompanyApi.pushToCrm(companyId, { person_id: personId });
      const refreshed = await targetCompanyApi.getCompany(companyId);
      setSelectedCompany(refreshed.data);
      fetchCompanies();
      showNotification(res.data.message || 'Pushed to Bidding CRM', 'success');
    } catch (err) {
      showNotification(err.response?.data?.detail || 'Failed to push to CRM', 'error');
    }
  };

  const handleDeleteCompany = async (companyId) => {
    try {
      await targetCompanyApi.deleteCompany(companyId);
      setSelectedCompany(null);
      fetchCompanies();
      showNotification('Company removed', 'info');
    } catch (err) {
      showNotification(err.response?.data?.detail || 'Failed to delete company', 'error');
    }
  };

  const handleExportCsv = async () => {
    try {
      const res = await targetCompanyApi.exportCsv({
        status: statusFilter !== 'all' ? statusFilter : undefined,
        has_email_only: hasEmailOnly || undefined,
      });
      const blob = new Blob([res.data], { type: 'text/csv' });
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'bitvivid_target_companies.csv';
      a.click();
      window.URL.revokeObjectURL(url);
    } catch {
      showNotification('Failed to export CSV', 'error');
    }
  };

  return (
    <div className="space-y-4">
      {/* Page Title */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold text-[#1E182B] flex items-center gap-2">
            <Crosshair className="w-5 h-5 text-[#6B46C1]" />
            <span>Target Company</span>
          </h1>
          <p className="text-xs text-[#6B6380]">
            Discover B2B &amp; Govt organizations to sell BitVivid products to, extract decision-maker emails, and analyze fit via local Ollama.
          </p>
        </div>

        <button
          type="button"
          onClick={handleExportCsv}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-white border border-[#E2DEEC] text-[#1E182B] hover:border-[#6B46C1] shadow-xs cursor-pointer self-start"
        >
          <Download className="w-3.5 h-3.5 text-[#6B46C1]" />
          <span>Export CSV</span>
        </button>
      </div>

      {/* KPI Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        {[
          { label: 'Target Companies', value: stats.total_companies, icon: Building2 },
          { label: 'With Emails', value: stats.with_emails, icon: Mail },
          /* { label: 'High Fit (70+)', value: stats.high_fit, icon: Sparkles }, */
          { label: 'Pending AI', value: stats.pending_ai, icon: Clock },
          { label: 'Pushed to CRM', value: stats.in_crm, icon: Flame },
        ].map((card) => {
          const Icon = card.icon;
          return (
            <div key={card.label} className="bg-white rounded-2xl border border-[#E2DEEC] p-3.5 shadow-xs">
              <div className="flex items-center justify-between text-xs text-[#6B6380]">
                <span>{card.label}</span>
                <Icon className="w-4 h-4 text-[#6B46C1]" />
              </div>
              <div className="text-xl font-bold text-[#1E182B] mt-1 font-mono">{card.value}</div>
            </div>
          );
        })}
      </div>

      {/* Discovery & Ollama Search Panel */}
      <ProspectSearchPanel
        presets={presets}
        ollamaStatus={ollamaStatus}
        scanStatus={scanStatus}
        pendingAiCount={stats.pending_ai}
        onStartDiscovery={handleStartDiscovery}
        onStopScan={handleStopScan}
        onAnalyzePending={handleAnalyzePending}
        onRefreshOllama={loadPresets}
      />

      {/* Filter Toolbar */}
      <div className="bg-white rounded-2xl border border-[#E2DEEC] shadow-xs p-3.5 flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="w-3.5 h-3.5 text-[#8C82A0] absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => {
              setPage(1);
              setSearch(e.target.value);
            }}
            placeholder="Search company, domain, industry, location..."
            className="w-full pl-8 pr-3 py-1.5 text-xs rounded-xl border border-[#E2DEEC] bg-[#FAF9FD] focus:bg-white focus:outline-none focus:border-[#6B46C1]"
          />
        </div>

        <select
          value={statusFilter}
          onChange={(e) => {
            setPage(1);
            setStatusFilter(e.target.value);
          }}
          className="px-3 py-1.5 text-xs rounded-xl border border-[#E2DEEC] bg-[#FAF9FD] font-semibold text-[#1E182B]"
        >
          <option value="all">All Statuses</option>
          <option value="New">New</option>
          <option value="Shortlisted">Shortlisted</option>
          <option value="In CRM">In CRM</option>
          <option value="Ignored">Ignored</option>
        </select>

        <select
          value={sectorFilter}
          onChange={(e) => {
            setPage(1);
            setSectorFilter(e.target.value);
          }}
          className="px-3 py-1.5 text-xs rounded-xl border border-[#E2DEEC] bg-[#FAF9FD] font-semibold text-[#1E182B]"
        >
          <option value="all">All Sectors (Govt + Private)</option>
          <option value="Government / PSU">Government / PSU</option>
          <option value="Private">Private</option>
        </select>

        <select
          value={analysisFilter}
          onChange={(e) => {
            setPage(1);
            setAnalysisFilter(e.target.value);
          }}
          className="px-3 py-1.5 text-xs rounded-xl border border-[#E2DEEC] bg-[#FAF9FD] font-semibold text-[#1E182B]"
        >
          <option value="all">All AI States</option>
          <option value="Analyzed">Analyzed</option>
          <option value="Pending AI Analysis">Pending AI Analysis</option>
          <option value="Analysis Failed">Analysis Failed</option>
        </select>

        <select
          value={sortBy}
          onChange={(e) => {
            setPage(1);
            setSortBy(e.target.value);
          }}
          className="px-3 py-1.5 text-xs rounded-xl border border-[#E2DEEC] bg-[#FAF9FD] font-semibold text-[#1E182B]"
          title="Sort companies"
        >
          {/* <option value="fit_score">Sort: Best Fit</option> */}
          <option value="created_at">Sort: Newest</option>
          <option value="company_name">Sort: Name</option>
        </select>

        <select
          value={limit}
          onChange={(e) => {
            setPage(1);
            setLimit(Number(e.target.value));
          }}
          className="px-3 py-1.5 text-xs rounded-xl border border-[#E2DEEC] bg-[#FAF9FD] font-semibold text-[#1E182B]"
          title="Rows per page"
        >
          <option value={25}>25 / page</option>
          <option value={50}>50 / page</option>
          <option value={100}>100 / page</option>
        </select>

        <label className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#4A4260] cursor-pointer">
          <input
            type="checkbox"
            checked={hasEmailOnly}
            onChange={(e) => {
              setPage(1);
              setHasEmailOnly(e.target.checked);
            }}
            className="rounded border-[#D8BFD8] text-[#6B46C1]"
          />
          <span>Has Emails Only</span>
        </label>

        <label className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#4A4260] cursor-pointer">
          <input
            type="checkbox"
            checked={includeRejected}
            onChange={(e) => {
              setPage(1);
              setIncludeRejected(e.target.checked);
            }}
            className="rounded border-[#D8BFD8] text-[#6B46C1]"
          />
          <span>Show Rejected</span>
        </label>

        <button
          type="button"
          onClick={fetchCompanies}
          className="p-1.5 rounded-xl border border-[#E2DEEC] text-[#6B6380] hover:text-[#6B46C1] cursor-pointer"
          title="Refresh list"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
        </button>
      </div>

      {/* Companies Table */}
      <div className="bg-white rounded-2xl border border-[#E2DEEC] shadow-xs overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="bg-[#FAF9FD] border-b border-[#E2DEEC] text-[11px] font-bold uppercase tracking-wider text-[#5B5370]">
                <th className="py-3 px-4">Company &amp; Source</th>
                <th className="py-3 px-4">Why Target &amp; Buyer Type</th>
                {/* <th className="py-3 px-4">Fit Score</th> */}
                <th className="py-3 px-4">Primary Email &amp; Contacts</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#EFEBF7] text-xs">
              {companies.length === 0 ? (
                <tr>
                  <td colSpan={5} className="py-10 text-center text-[#6B6380]">
                    {loading
                      ? 'Loading target companies...'
                      : 'No target companies yet. Pick a preset or enter a product & industry above and click "Find Companies".'}
                  </td>
                </tr>
              ) : (
                companies.map((comp) => (
                  <tr
                    key={comp.id}
                    onClick={() => setSelectedCompany(comp)}
                    className="hover:bg-[#FAF9FD] transition cursor-pointer"
                  >
                    <td className="py-3 px-4">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span className="font-bold text-[#1E182B]">{comp.company_name}</span>
                        {comp.sector && (
                          <span
                            className={`px-1.5 py-0.5 rounded-md text-[10px] font-semibold border ${
                              comp.sector === 'Government / PSU'
                                ? 'bg-sky-50 text-sky-800 border-sky-200'
                                : 'bg-slate-50 text-slate-700 border-slate-200'
                            }`}
                          >
                            {comp.sector === 'Government / PSU' ? 'Govt / PSU' : 'Private'}
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-2 text-[11px] text-[#6B6380] mt-0.5 flex-wrap">
                        <a
                          href={comp.website_url}
                          target="_blank"
                          rel="noreferrer"
                          onClick={(e) => e.stopPropagation()}
                          className="inline-flex items-center gap-1 text-[#6B46C1] font-medium hover:underline"
                        >
                          <span>{comp.domain}</span>
                          <ExternalLink className="w-2.5 h-2.5" />
                        </a>
                        {comp.discovery_source && (
                          <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-[#F3EFFB] text-[#553C9A] font-semibold">
                            Found via: {comp.discovery_source}
                            {comp.source_url && (
                              <a
                                href={comp.source_url}
                                target="_blank"
                                rel="noreferrer"
                                onClick={(e) => e.stopPropagation()}
                                title={comp.source_query || comp.source_url}
                                className="hover:text-[#1E182B]"
                              >
                                <ExternalLink className="w-2.5 h-2.5" />
                              </a>
                            )}
                          </span>
                        )}
                        {comp.location && <span>• {comp.location}</span>}
                      </div>
                    </td>

                    <td className="py-3 px-4 max-w-[260px]">
                      <div className="font-semibold text-[#1E182B]">{comp.buyer_type || '—'}</div>
                      {comp.fit_reason ? (
                        <div className="text-[11px] text-[#5B5370] line-clamp-2 mt-0.5" title={comp.fit_reason}>
                          {comp.fit_reason}
                        </div>
                      ) : comp.matched_products?.length > 0 ? (
                        <div className="text-[11px] text-[#553C9A] truncate">
                          {comp.matched_products.slice(0, 2).join(', ')}
                        </div>
                      ) : null}
                    </td>

                    {/* Fit Score column commented out per user request
                    <td className="py-3 px-4">
                      {comp.analysis_status === 'Analyzed' && comp.fit_score != null ? (
                        <div>
                          <span
                            title={
                              comp.score_breakdown
                                ? `Intent ${comp.score_breakdown.intent}/35 • AI Fit ${comp.score_breakdown.ai_fit}/35 • India ${comp.score_breakdown.india}/15 • Contacts ${comp.score_breakdown.contacts}/15`
                                : undefined
                            }
                            className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-bold border ${
                              comp.fit_score >= 70
                                ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                                : comp.fit_score >= 45
                                ? 'bg-amber-50 text-amber-800 border-amber-200'
                                : 'bg-rose-50 text-rose-800 border-rose-200'
                            }`}
                          >
                            {comp.fit_score}/100
                          </span>
                          {comp.score_breakdown && (
                            <div className="text-[10px] text-[#6B6380] mt-0.5 font-mono">
                              I:{comp.score_breakdown.intent} A:{comp.score_breakdown.ai_fit} IN:{comp.score_breakdown.india} C:{comp.score_breakdown.contacts}
                            </div>
                          )}
                        </div>
                      ) : (
                        <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-semibold bg-amber-50 text-amber-800 border border-amber-200">
                          {comp.analysis_status}
                        </span>
                      )}
                    </td>
                    */}

                    <td className="py-3 px-4">
                      {comp.primary_email ? (
                        <div>
                          <div className="font-mono text-[#1E182B]">{comp.primary_email}</div>
                          <div className="text-[11px] text-[#6B6380]">
                            {comp.people_count} contact{comp.people_count === 1 ? '' : 's'}
                          </div>
                        </div>
                      ) : (
                        <span className="text-[#8C82A0]">No email found</span>
                      )}
                    </td>

                    <td className="py-3 px-4">
                      <span
                        className={`inline-flex px-2 py-0.5 rounded-full text-[11px] font-bold ${
                          comp.status === 'In CRM'
                            ? 'bg-[#F3EFFB] text-[#553C9A]'
                            : comp.status === 'Shortlisted'
                            ? 'bg-emerald-50 text-emerald-700'
                            : comp.status === 'Ignored'
                            ? 'bg-slate-100 text-slate-600'
                            : 'bg-purple-50 text-purple-800'
                        }`}
                      >
                        {comp.status}
                      </span>
                    </td>

                    <td className="py-3 px-4 text-right">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          setSelectedCompany(comp);
                        }}
                        className="px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-[#F3EFFB] text-[#553C9A] hover:bg-[#E9E2F8] cursor-pointer"
                      >
                        Details &amp; Pitch
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        {pages > 1 && (
          <div className="px-4 py-3 border-t border-[#E2DEEC] bg-[#FAF9FD] flex items-center justify-between text-xs text-[#6B6380]">
            <span>
              Showing page {page} of {pages} ({total} total)
            </span>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="p-1.5 rounded-lg border border-[#E2DEEC] bg-white disabled:opacity-40 cursor-pointer"
              >
                <ChevronLeft className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                disabled={page >= pages}
                onClick={() => setPage((p) => Math.min(pages, p + 1))}
                className="p-1.5 rounded-lg border border-[#E2DEEC] bg-white disabled:opacity-40 cursor-pointer"
              >
                <ChevronRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Company Details Drawer */}
      <TargetCompanyDrawer
        company={selectedCompany}
        isOpen={Boolean(selectedCompany)}
        onClose={() => setSelectedCompany(null)}
        onAnalyzeCompany={handleAnalyzeCompany}
        onUpdateCompany={handleUpdateCompany}
        onAddPerson={handleAddPerson}
        onPushToCrm={handlePushToCrm}
        onDeleteCompany={handleDeleteCompany}
      />
    </div>
  );
};
