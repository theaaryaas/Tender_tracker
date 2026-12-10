import React, { useState, useEffect } from 'react';
import { useApp } from '../../context/AppContext';
import { crmApi } from '../../utils/api';
import {
  Users,
  Search,
  Plus,
  Flame,
  Snowflake,
  Phone,
  Mail,
  Building2,
  Calendar,
  Eye,
  Lock,
  Globe,
  Edit2,
  Trash2,
  FileText,
  ExternalLink,
  RefreshCw,
  X,
  CheckCircle2,
  MessageSquare,
  Upload,
  Download,
  FileSpreadsheet,
  AlertCircle,
  Clock,
  History,
  Linkedin,
  ChevronLeft,
  ChevronRight
} from 'lucide-react';

export const BiddingCRMView = () => {
  const { user, isSuperAdmin, isManager, showNotification, openTenderDrawer } = useApp();
  const canDeleteRecords = isSuperAdmin || (user?.permissions || []).includes('can_delete_tenders');

  const [records, setRecords] = useState([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [limit, setLimit] = useState(25);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [leadStatusFilter, setLeadStatusFilter] = useState(''); // '' | 'Hot' | 'Warm' | 'Cold'
  const [biddingStatusFilter, setBiddingStatusFilter] = useState(''); // '' | 'Reviewing' | 'Bidding' | 'Bidded' | 'Rejected'
  const [myRecordsOnly, setMyRecordsOnly] = useState(false);
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [selectedIds, setSelectedIds] = useState([]);
  const [isExporting, setIsExporting] = useState(false);
  const [isBulkDeleting, setIsBulkDeleting] = useState(false);

  // Modal State for Manual Entry / Edit
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [editingRecord, setEditingRecord] = useState(null);
  const [formData, setFormData] = useState({
    company_name: '',
    client_name: '',
    client_designation: '',
    client_phone: '',
    client_email: '',
    linkedin_url: '',
    bidding_status: 'Reviewing',
    tender_end_date: '',
    remarks: '',
    lead_status: 'Warm',
    visibility: 'all'
  });
  const [modalSubmitting, setModalSubmitting] = useState(false);

  // Remarks Quick-Edit Modal
  const [isRemarksModalOpen, setIsRemarksModalOpen] = useState(false);
  const [remarksRecord, setRemarksRecord] = useState(null);
  const [remarksText, setRemarksText] = useState('');

  // Bulk Import Modal State
  const [isImportModalOpen, setIsImportModalOpen] = useState(false);
  const [selectedFile, setSelectedFile] = useState(null);
  const [isImporting, setIsImporting] = useState(false);
  const [importFeedback, setImportFeedback] = useState(null);

  // Fetch CRM Records
  const fetchRecords = async () => {
    try {
      setLoading(true);
      const res = await crmApi.getRecords({
        page,
        limit,
        search: search.trim() || undefined,
        lead_status: leadStatusFilter || undefined,
        bidding_status: biddingStatusFilter || undefined,
        my_records: myRecordsOnly,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined
      });
      setRecords(res.data.items || []);
      setTotal(res.data.total || 0);
      setSelectedIds([]);
    } catch (err) {
      showNotification('Failed to load CRM records', 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchRecords();
  }, [search, leadStatusFilter, biddingStatusFilter, myRecordsOnly, dateFrom, dateTo, page, limit]);

  const totalPages = Math.max(1, Math.ceil(total / limit));

  const formatLocalDate = (d) => {
    const year = d.getFullYear();
    const month = String(d.getMonth() + 1).padStart(2, '0');
    const day = String(d.getDate()).padStart(2, '0');
    return `${year}-${month}-${day}`;
  };

  const applyDatePreset = (preset) => {
    const today = new Date();
    const todayStr = formatLocalDate(today);
    if (preset === 'today') {
      setDateFrom(todayStr);
      setDateTo(todayStr);
    } else if (preset === '7d') {
      const start = new Date(today);
      start.setDate(start.getDate() - 6);
      setDateFrom(formatLocalDate(start));
      setDateTo(todayStr);
    } else if (preset === 'month') {
      const start = new Date(today.getFullYear(), today.getMonth(), 1);
      setDateFrom(formatLocalDate(start));
      setDateTo(todayStr);
    } else {
      setDateFrom('');
      setDateTo('');
    }
    setPage(1);
  };

  // Format Date-Time helper
  const formatDateTime = (dateStr) => {
    if (!dateStr) return 'N/A';
    try {
      const d = new Date(dateStr);
      if (isNaN(d.getTime())) return dateStr;
      return d.toLocaleDateString('en-IN', {
        day: '2-digit',
        month: 'short',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit'
      });
    } catch {
      return dateStr;
    }
  };

  const isRecordUpdated = (rec) => {
    if (!rec?.updated_at || !rec?.created_at) return false;
    const created = new Date(rec.created_at).getTime();
    const updated = new Date(rec.updated_at).getTime();
    return updated - created > 2000;
  };

  // 1-Click Cycle Status (Hot -> Warm -> Cold -> Hot)
  const handleToggleStatus = async (record) => {
    const order = ['Warm', 'Hot', 'Cold'];
    const currentIndex = order.indexOf(record.lead_status);
    const nextStatus = order[(currentIndex + 1) % order.length];

    try {
      await crmApi.updateRecord(record.id, { lead_status: nextStatus });
      setRecords((prev) =>
        prev.map((r) => (r.id === record.id ? { ...r, lead_status: nextStatus, updated_at: new Date().toISOString() } : r))
      );
      showNotification(`Record updated to ${nextStatus}`, 'success');
    } catch (err) {
      showNotification('Failed to update status', 'error');
    }
  };

  // Toggle Bidding Stage
  const handleToggleBiddingStatus = async (record, nextStatus) => {
    try {
      await crmApi.updateRecord(record.id, { bidding_status: nextStatus });
      setRecords((prev) =>
        prev.map((r) => (r.id === record.id ? { ...r, bidding_status: nextStatus, updated_at: new Date().toISOString() } : r))
      );
      showNotification(`Bidding stage updated to ${nextStatus}`, 'success');
    } catch (err) {
      showNotification('Failed to update bidding stage', 'error');
    }
  };

  // Handle Bulk Import
  const handleImportSubmit = async (e) => {
    e.preventDefault();
    if (!selectedFile) {
      setImportFeedback({ type: 'error', message: 'Please select a file to import.' });
      return;
    }

    setIsImporting(true);
    setImportFeedback(null);

    const uploadData = new FormData();
    uploadData.append('file', selectedFile);

    try {
      const res = await crmApi.importRecords(uploadData);
      setImportFeedback({
        type: 'success',
        message: res.data.message || `Successfully processed ${res.data.total_imported} records.`
      });
      showNotification(res.data.message || `Imported ${res.data.total_imported} leads`, 'success');
      fetchRecords();
      setTimeout(() => {
        setIsImportModalOpen(false);
        setSelectedFile(null);
        setImportFeedback(null);
      }, 1500);
    } catch (err) {
      const msg = err.response?.data?.detail || 'Failed to import file. Please check format.';
      setImportFeedback({ type: 'error', message: msg });
      showNotification(msg, 'error');
    } finally {
      setIsImporting(false);
    }
  };

  // Open Create Modal
  const handleOpenCreate = () => {
    setEditingRecord(null);
    setFormData({
      company_name: '',
      client_name: '',
      client_designation: '',
      client_phone: '',
      client_email: '',
      linkedin_url: '',
      bidding_status: 'Reviewing',
      tender_end_date: '',
      remarks: '',
      lead_status: 'Warm',
      visibility: 'all'
    });
    setIsModalOpen(true);
  };

  // Open Edit Modal
  const handleOpenEdit = (rec) => {
    setEditingRecord(rec);
    setFormData({
      company_name: rec.company_name,
      client_name: rec.client_name || '',
      client_designation: rec.client_designation || '',
      client_phone: rec.client_phone || '',
      client_email: rec.client_email || '',
      linkedin_url: rec.linkedin_url || '',
      bidding_status: rec.bidding_status || 'Reviewing',
      tender_end_date: rec.tender_end_date || rec.tender?.closing_date || '',
      remarks: rec.remarks || '',
      lead_status: rec.lead_status || 'Warm',
      visibility: rec.visibility || 'all'
    });
    setIsModalOpen(true);
  };

  // Submit Modal
  const handleSubmitForm = async (e) => {
    e.preventDefault();
    if (!formData.company_name.trim()) {
      showNotification('Company name is required', 'error');
      return;
    }

    setModalSubmitting(true);
    try {
      if (editingRecord) {
        await crmApi.updateRecord(editingRecord.id, formData);
        showNotification('CRM record updated successfully', 'success');
      } else {
        await crmApi.createManual(formData);
        showNotification('New CRM record created successfully', 'success');
      }
      setIsModalOpen(false);
      fetchRecords();
    } catch (err) {
      showNotification('Error saving CRM record', 'error');
    } finally {
      setModalSubmitting(false);
    }
  };

  // Save Quick Remarks
  const handleSaveRemarks = async () => {
    if (!remarksRecord) return;
    try {
      await crmApi.updateRecord(remarksRecord.id, { remarks: remarksText });
      setRecords((prev) =>
        prev.map((r) => (r.id === remarksRecord.id ? { ...r, remarks: remarksText, updated_at: new Date().toISOString() } : r))
      );
      showNotification('Remarks updated', 'success');
      setIsRemarksModalOpen(false);
    } catch (err) {
      showNotification('Failed to update remarks', 'error');
    }
  };

  // Existing delete permission check
  const canDeleteRecord = (rec) =>
    canDeleteRecords && (isSuperAdmin || isManager || rec.user_id === user?.id);

  const deletableRecords = records.filter(canDeleteRecord);
  const allDeletableSelected =
    deletableRecords.length > 0 && deletableRecords.every((r) => selectedIds.includes(r.id));

  const toggleSelectAll = () => {
    if (allDeletableSelected) {
      setSelectedIds([]);
    } else {
      setSelectedIds(deletableRecords.map((r) => r.id));
    }
  };

  const toggleSelectOne = (id) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  // Export CSV
  const handleExportCsv = async () => {
    try {
      setIsExporting(true);
      const res = await crmApi.exportCsv({
        search: search.trim() || undefined,
        lead_status: leadStatusFilter || undefined,
        bidding_status: biddingStatusFilter || undefined,
        my_records: myRecordsOnly,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined
      });
      const blob = new Blob([res.data], { type: 'text/csv;charset=utf-8;' });
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `CRM_Bidding_Records_${new Date().toISOString().slice(0, 10)}.csv`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
      showNotification('CSV exported successfully', 'success');
    } catch (err) {
      showNotification('Failed to export CSV', 'error');
    } finally {
      setIsExporting(false);
    }
  };

  // Bulk Delete Selected Records
  const handleBulkDelete = async () => {
    if (selectedIds.length === 0) return;
    if (!window.confirm(`Are you sure you want to delete ${selectedIds.length} selected CRM record(s)?`)) {
      return;
    }
    try {
      setIsBulkDeleting(true);
      const res = await crmApi.bulkDelete(selectedIds);
      const deletedSet = new Set(selectedIds);
      const releasedTenderIds = res.data?.released_tender_ids || [];

      setRecords((prev) => prev.filter((r) => !deletedSet.has(r.id)));
      setTotal((prev) => Math.max(0, prev - selectedIds.length));
      setSelectedIds([]);

      releasedTenderIds.forEach((tid) => {
        window.dispatchEvent(
          new CustomEvent('tender:updated', {
            detail: { id: tid, is_claimed: false, assigned_to: null, status: 'New' }
          })
        );
      });

      showNotification(res.data?.message || `Deleted ${deletedSet.size} record(s)`, 'info');
    } catch (err) {
      const msg = err.response?.data?.detail || 'Failed to delete selected records';
      showNotification(msg, 'error');
    } finally {
      setIsBulkDeleting(false);
    }
  };

  // Delete Record
  const handleDelete = async (id) => {
    if (!window.confirm('Are you sure you want to delete this CRM record?')) return;
    const rec = records.find((r) => r.id === id);
    try {
      await crmApi.deleteRecord(id);
      setRecords((prev) => prev.filter((r) => r.id !== id));
      if (rec?.tender_id) {
        window.dispatchEvent(
          new CustomEvent('tender:updated', {
            detail: { id: rec.tender_id, is_claimed: false, assigned_to: null, status: 'New' }
          })
        );
      }
      showNotification('CRM record deleted and tender released', 'info');
    } catch (err) {
      showNotification('Failed to delete record', 'error');
    }
  };

  return (
    <div className="space-y-5 w-full">

      {/* 1. TOP HEADER BANNER */}
      <div className="bg-white p-5 rounded-2xl border border-[#E2DEEC] shadow-sm flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <div className="flex items-center space-x-2">
            <h1 className="text-xl font-bold text-[#1E182B] tracking-tight">
              Bidding CRM & Outreach
            </h1>
            <span className="bg-[#EFEBF8] text-[#6B46C1] text-xs font-bold px-2.5 py-0.5 rounded-full border border-[#D8BFD8]">
              {total} Opportunities
            </span>
          </div>
          <p className="text-xs text-[#584E6B] mt-1">
            Track client interactions, bidding stages, tender deadlines, and outreach across all opportunities.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {/* Bulk Delete Selected Button */}
          {canDeleteRecords && selectedIds.length > 0 && (
            <button
              onClick={handleBulkDelete}
              disabled={isBulkDeleting}
              className="inline-flex items-center space-x-1.5 px-3.5 py-2 bg-red-600 hover:bg-red-700 text-white text-xs font-semibold rounded-xl transition cursor-pointer shadow-xs disabled:opacity-50"
            >
              <Trash2 className="w-4 h-4" />
              <span>{isBulkDeleting ? 'Deleting...' : `Delete Selected (${selectedIds.length})`}</span>
            </button>
          )}

          {/* Export CSV Button */}
          <button
            onClick={handleExportCsv}
            disabled={isExporting || records.length === 0}
            className="inline-flex items-center space-x-1.5 px-3.5 py-2 border border-[#E2DEEC] text-[#1E182B] hover:bg-[#FAF9FD] text-xs font-semibold rounded-xl transition cursor-pointer shadow-xs disabled:opacity-50"
            title="Export current CRM view as CSV"
          >
            <Download className="w-4 h-4 text-[#6B46C1]" />
            <span>{isExporting ? 'Exporting...' : 'Export CSV'}</span>
          </button>

          {/* Bulk Import Button */}
          <button
            onClick={() => {
              setSelectedFile(null);
              setImportFeedback(null);
              setIsImportModalOpen(true);
            }}
            className="inline-flex items-center space-x-1.5 px-3.5 py-2 border border-[#6B46C1]/40 text-[#6B46C1] hover:bg-[#FAF9FD] text-xs font-semibold rounded-xl transition cursor-pointer shadow-xs"
            title="Import Excel (.xlsx) or CSV"
          >
            <FileSpreadsheet className="w-4 h-4 text-[#6B46C1]" />
            <span>Import Leads</span>
          </button>

          {/* Add Record Button */}
          <button
            onClick={handleOpenCreate}
            className="inline-flex items-center space-x-1.5 px-4 py-2 bg-[#6B46C1] hover:bg-[#553C9A] text-white text-xs font-semibold rounded-xl transition cursor-pointer shadow-xs"
          >
            <Plus className="w-4 h-4" />
            <span>Add New Record</span>
          </button>
        </div>
      </div>

      {/* 2. FILTER & SEARCH BAR */}
      <div className="bg-white p-4 rounded-xl border border-[#E2DEEC] shadow-xs space-y-3">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          <div className="relative flex-1 max-w-md">
            <Search className="w-4 h-4 text-[#8C82A0] absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
              placeholder="Search company, client, remarks, or tender ID..."
              className="w-full bg-[#FAF9FD] border border-[#E2DEEC] text-xs rounded-lg pl-9 pr-3 py-2 outline-none focus:border-[#6B46C1] focus:bg-white text-[#1E182B] placeholder:text-[#8C82A0]"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* Status Filter */}
            <div className="flex bg-[#FAF9FD] p-1 border border-[#E2DEEC] rounded-lg text-xs font-semibold">
              <button
                onClick={() => { setLeadStatusFilter(''); setPage(1); }}
                className={`px-3 py-1 rounded-md transition ${!leadStatusFilter ? 'bg-white shadow-xs text-[#6B46C1] font-bold' : 'text-[#584E6B]'}`}
              >
                All Status
              </button>
              <button
                onClick={() => { setLeadStatusFilter('Hot'); setPage(1); }}
                className={`px-2.5 py-1 rounded-md transition flex items-center space-x-1 ${leadStatusFilter === 'Hot' ? 'bg-[#FFF0F0] text-[#DC2626] font-bold shadow-xs' : 'text-[#584E6B]'}`}
              >
                <Flame className="w-3.5 h-3.5 text-[#DC2626]" />
                <span>Hot</span>
              </button>
              <button
                onClick={() => { setLeadStatusFilter('Warm'); setPage(1); }}
                className={`px-2.5 py-1 rounded-md transition flex items-center space-x-1 ${leadStatusFilter === 'Warm' ? 'bg-[#FFF2E5] text-[#EA580C] font-bold shadow-xs' : 'text-[#584E6B]'}`}
              >
                <Flame className="w-3.5 h-3.5 text-[#EA580C]" />
                <span>Warm</span>
              </button>
              <button
                onClick={() => { setLeadStatusFilter('Cold'); setPage(1); }}
                className={`px-2.5 py-1 rounded-md transition flex items-center space-x-1 ${leadStatusFilter === 'Cold' ? 'bg-[#EDF8FD] text-[#0284C7] font-bold shadow-xs' : 'text-[#584E6B]'}`}
              >
                <Snowflake className="w-3.5 h-3.5 text-[#0284C7]" />
                <span>Cold</span>
              </button>
            </div>

            {/* Bidding Stage Filter */}
            <div className="flex bg-[#FAF9FD] p-1 border border-[#E2DEEC] rounded-lg text-xs font-semibold">
              <button
                onClick={() => { setBiddingStatusFilter(''); setPage(1); }}
                className={`px-3 py-1 rounded-md transition ${!biddingStatusFilter ? 'bg-white shadow-xs text-[#6B46C1] font-bold' : 'text-[#584E6B]'}`}
              >
                All Stages
              </button>
              <button
                onClick={() => { setBiddingStatusFilter('Reviewing'); setPage(1); }}
                className={`px-2.5 py-1 rounded-md transition ${biddingStatusFilter === 'Reviewing' ? 'bg-[#FEF3C7] text-[#B45309] font-bold shadow-xs' : 'text-[#584E6B]'}`}
              >
                Reviewing
              </button>
              <button
                onClick={() => { setBiddingStatusFilter('Bidding'); setPage(1); }}
                className={`px-2.5 py-1 rounded-md transition ${biddingStatusFilter === 'Bidding' ? 'bg-[#E0E7FF] text-[#4338CA] font-bold shadow-xs' : 'text-[#584E6B]'}`}
              >
                Bidding
              </button>
              <button
                onClick={() => { setBiddingStatusFilter('Bidded'); setPage(1); }}
                className={`px-2.5 py-1 rounded-md transition ${biddingStatusFilter === 'Bidded' ? 'bg-[#D1FAE5] text-[#065F46] font-bold shadow-xs' : 'text-[#584E6B]'}`}
              >
                Bidded
              </button>
              <button
                onClick={() => { setBiddingStatusFilter('Rejected'); setPage(1); }}
                className={`px-2.5 py-1 rounded-md transition ${biddingStatusFilter === 'Rejected' ? 'bg-[#FFE4E6] text-[#BE123C] font-bold shadow-xs' : 'text-[#584E6B]'}`}
              >
                Rejected
              </button>
            </div>

            {/* My Records Toggle */}
            <button
              onClick={() => { setMyRecordsOnly(!myRecordsOnly); setPage(1); }}
              className={`px-3 py-1.5 text-xs font-semibold rounded-lg border transition ${myRecordsOnly ? 'bg-[#6B46C1] text-white border-[#6B46C1]' : 'bg-[#FAF9FD] text-[#584E6B] border-[#E2DEEC] hover:bg-white'}`}
            >
              My Bids Only
            </button>
          </div>
        </div>

        {/* Date / Date-Range Filter Row */}
        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[#F0EDF6]">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="inline-flex items-center space-x-1.5 text-[#584E6B] font-semibold">
              <Calendar className="w-3.5 h-3.5 text-[#6B46C1]" />
              <span>Date Entered:</span>
            </span>

            <div className="flex items-center space-x-1.5">
              <label className="text-[11px] text-[#8C82A0] font-medium" htmlFor="crm-date-from">From</label>
              <input
                id="crm-date-from"
                type="date"
                value={dateFrom}
                max={dateTo || undefined}
                onChange={(e) => {
                  setDateFrom(e.target.value);
                  setPage(1);
                }}
                className="bg-[#FAF9FD] border border-[#E2DEEC] text-xs rounded-lg px-2.5 py-1 outline-none focus:border-[#6B46C1] focus:bg-white text-[#1E182B]"
              />
            </div>

            <div className="flex items-center space-x-1.5">
              <label className="text-[11px] text-[#8C82A0] font-medium" htmlFor="crm-date-to">To</label>
              <input
                id="crm-date-to"
                type="date"
                value={dateTo}
                min={dateFrom || undefined}
                onChange={(e) => {
                  setDateTo(e.target.value);
                  setPage(1);
                }}
                className="bg-[#FAF9FD] border border-[#E2DEEC] text-xs rounded-lg px-2.5 py-1 outline-none focus:border-[#6B46C1] focus:bg-white text-[#1E182B]"
              />
            </div>

            <div className="flex items-center space-x-1 bg-[#FAF9FD] p-1 border border-[#E2DEEC] rounded-lg text-[11px] font-semibold">
              <button
                type="button"
                onClick={() => applyDatePreset('today')}
                className="px-2 py-0.5 rounded text-[#584E6B] hover:bg-white hover:text-[#6B46C1] transition cursor-pointer"
              >
                Today
              </button>
              <button
                type="button"
                onClick={() => applyDatePreset('7d')}
                className="px-2 py-0.5 rounded text-[#584E6B] hover:bg-white hover:text-[#6B46C1] transition cursor-pointer"
              >
                Last 7 Days
              </button>
              <button
                type="button"
                onClick={() => applyDatePreset('month')}
                className="px-2 py-0.5 rounded text-[#584E6B] hover:bg-white hover:text-[#6B46C1] transition cursor-pointer"
              >
                This Month
              </button>
            </div>

            {(dateFrom || dateTo) && (
              <button
                type="button"
                onClick={() => applyDatePreset('clear')}
                className="inline-flex items-center space-x-1 px-2 py-1 text-[11px] font-semibold text-[#DC2626] bg-[#FFF0F0] hover:bg-[#FFE4E6] rounded-lg transition cursor-pointer"
              >
                <X className="w-3 h-3" />
                <span>Clear Dates</span>
              </button>
            )}
          </div>
        </div>
      </div>

      {/* 3. DATA TABLE */}
      <div className="bg-white rounded-xl border border-[#E2DEEC] shadow-xs overflow-hidden">
        {loading ? (
          <div className="py-20 flex flex-col items-center justify-center space-y-3">
            <RefreshCw className="w-6 h-6 animate-spin text-[#6B46C1]" />
            <span className="text-xs text-[#584E6B] font-medium">Loading bidding records...</span>
          </div>
        ) : records.length === 0 ? (
          <div className="py-16 text-center space-y-2">
            <Building2 className="w-10 h-10 text-[#8C82A0] mx-auto opacity-40" />
            <h3 className="text-sm font-bold text-[#1E182B]">No Bidding CRM Records Found</h3>
            <p className="text-xs text-[#584E6B] max-w-sm mx-auto">
              Start by clicking "Pick Tender" from the master tender list or manually add an engagement lead above.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="bg-[#FAF9FD] border-b border-[#E2DEEC] text-[#584E6B] font-bold uppercase text-[10px] tracking-wider">
                  <th className="py-3 px-4">Date Entered</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4">Bidding Stage</th>
                  <th className="py-3 px-4">Tender End Date</th>
                  <th className="py-3 px-4">Company Name</th>
                  <th className="py-3 px-4">Client Contact</th>
                  <th className="py-3 px-4">Phone & Email</th>
                  <th className="py-3 px-4">Remarks</th>
                  <th className="py-3 px-4">Last Updated</th>
                  <th className="py-3 px-4">Visibility</th>
                  <th className="py-3 px-4 text-right">Actions</th>
                  {canDeleteRecords && (
                    <th className="py-3 px-3 text-center w-10" title="Select all deletable records">
                      <input
                        type="checkbox"
                        checked={allDeletableSelected}
                        onChange={toggleSelectAll}
                        disabled={deletableRecords.length === 0}
                        className="w-3.5 h-3.5 rounded border-[#D8BFD8] text-[#6B46C1] focus:ring-[#6B46C1] cursor-pointer disabled:opacity-40"
                        aria-label="Select all records for deletion"
                      />
                    </th>
                  )}
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2DEEC]">
                {records.map((rec) => {
                  const isHot = rec.lead_status === 'Hot';
                  const isCold = rec.lead_status === 'Cold';

                  return (
                    <tr key={rec.id} className="hover:bg-[#FAF9FD]/80 transition">

                      {/* Date Entered */}
                      <td className="py-3.5 px-4 font-semibold text-[#1E182B] whitespace-nowrap">
                        <div className="flex items-center space-x-1.5">
                          <Calendar className="w-3.5 h-3.5 text-[#8C82A0]" />
                          <span>{rec.entered_date || 'N/A'}</span>
                        </div>
                        {rec.user_name && (
                          <span className="text-[10px] text-[#8C82A0] block mt-0.5">
                            By: {rec.user_name}
                          </span>
                        )}
                      </td>

                      {/* Status 1-Click Cycle (Hot -> Warm -> Cold) */}
                      <td className="py-3.5 px-4 whitespace-nowrap">
                        <button
                          onClick={() => handleToggleStatus(rec)}
                          title="Click to cycle status: Hot -> Warm -> Cold"
                          className={`inline-flex items-center space-x-1 px-2.5 py-1 rounded-full font-bold text-[11px] transition cursor-pointer shadow-xs border ${isHot
                              ? 'bg-[#FFF0F0] text-[#DC2626] border-[#FECACA] hover:bg-[#FFE2E2]'
                              : isCold
                                ? 'bg-[#EDF8FD] text-[#0284C7] border-[#BAE6FD] hover:bg-[#E0F2FE]'
                                : 'bg-[#FFF2E5] text-[#EA580C] border-[#FED7AA] hover:bg-[#FFE4D0]'
                            }`}
                        >
                          {isHot ? (
                            <>
                              <Flame className="w-3 h-3 text-[#DC2626]" />
                              <span>Hot</span>
                            </>
                          ) : isCold ? (
                            <>
                              <Snowflake className="w-3 h-3 text-[#0284C7]" />
                              <span>Cold</span>
                            </>
                          ) : (
                            <>
                              <Flame className="w-3 h-3 text-[#EA580C]" />
                              <span>Warm</span>
                            </>
                          )}
                        </button>
                      </td>

                      {/* Bidding Stage Dropdown */}
                      <td className="py-3.5 px-4 whitespace-nowrap">
                        <select
                          value={rec.bidding_status || 'Reviewing'}
                          onChange={(e) => handleToggleBiddingStatus(rec, e.target.value)}
                          className={`text-[11px] font-bold py-1 px-2.5 rounded-full border cursor-pointer outline-none transition shadow-2xs ${rec.bidding_status === 'Bidded'
                              ? 'bg-[#ECFDF5] text-[#047857] border-[#A7F3D0] hover:bg-[#D1FAE5]'
                              : rec.bidding_status === 'Bidding'
                                ? 'bg-[#EEF2FF] text-[#4338CA] border-[#C7D2FE] hover:bg-[#E0E7FF]'
                                : rec.bidding_status === 'Rejected'
                                  ? 'bg-[#FFF1F2] text-[#BE123C] border-[#FECDD3] hover:bg-[#FFE4E6]'
                                  : 'bg-[#FFFBEB] text-[#B45309] border-[#FDE68A] hover:bg-[#FEF3C7]'
                            }`}
                        >
                          <option value="Reviewing">📋 Reviewing</option>
                          <option value="Bidding">⚡ Bidding</option>
                          <option value="Bidded">✅ Bidded</option>
                          <option value="Rejected">❌ Rejected</option>
                        </select>
                      </td>

                      {/* Tender End Date */}
                      <td className="py-3.5 px-4 whitespace-nowrap">
                        {rec.tender_end_date || rec.tender?.closing_date ? (
                          <div className="flex items-center space-x-1.5 font-medium text-[#1E182B]">
                            <Clock className="w-3.5 h-3.5 text-[#8C82A0]" />
                            <span>{rec.tender_end_date || rec.tender?.closing_date}</span>
                          </div>
                        ) : (
                          <span className="text-[#8C82A0] text-[11px] italic">—</span>
                        )}
                      </td>

                      {/* Company Name & Linked Tender */}
                      <td className="py-3.5 px-4 max-w-[200px]">
                        <div className="font-bold text-[#1E182B] truncate" title={rec.company_name}>
                          {rec.company_name}
                        </div>
                        {rec.tender ? (
                          <button
                            onClick={() => openTenderDrawer(rec.tender)}
                            className="inline-flex items-center space-x-1 text-[11px] text-[#6B46C1] hover:underline mt-0.5 cursor-pointer"
                          >
                            <span>{rec.tender.tender_id}</span>
                            <ExternalLink className="w-2.5 h-2.5" />
                          </button>
                        ) : (
                          <span className="text-[10px] text-[#8C82A0]">Off-portal bid</span>
                        )}
                      </td>

                      {/* Client Name, Designation & LinkedIn */}
                      <td className="py-3.5 px-4 max-w-[180px]">
                        <div className="flex items-center space-x-1.5">
                          <span className="font-semibold text-[#1E182B] truncate">
                            {rec.client_name || <span className="text-[#8C82A0] italic">Not entered</span>}
                          </span>
                          {rec.linkedin_url && (
                            <a
                              href={rec.linkedin_url.startsWith('http') ? rec.linkedin_url : `https://${rec.linkedin_url}`}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="text-[#0A66C2] hover:text-[#004182] inline-flex items-center shrink-0"
                              title="Open LinkedIn Profile"
                            >
                              <Linkedin className="w-3.5 h-3.5" />
                            </a>
                          )}
                        </div>
                        <div className="text-[10px] text-[#584E6B] truncate">
                          {rec.client_designation || <span className="text-[#8C82A0] italic">—</span>}
                        </div>
                      </td>

                      {/* Phone & Email */}
                      <td className="py-3.5 px-4 whitespace-nowrap space-y-1">
                        {rec.client_phone ? (
                          <a
                            href={`tel:${rec.client_phone}`}
                            className="flex items-center space-x-1.5 text-blue-700 hover:underline"
                          >
                            <Phone className="w-3 h-3" />
                            <span>{rec.client_phone}</span>
                          </a>
                        ) : (
                          <span className="text-[#8C82A0] text-[10px] italic">No phone</span>
                        )}

                        {rec.client_email ? (
                          <a
                            href={`mailto:${rec.client_email}`}
                            className="flex items-center space-x-1.5 text-purple-700 hover:underline"
                          >
                            <Mail className="w-3 h-3" />
                            <span className="max-w-[130px] truncate">{rec.client_email}</span>
                          </a>
                        ) : null}
                      </td>

                      {/* Remarks (Conversation notes) */}
                      <td className="py-3.5 px-4 max-w-[240px]">
                        <div
                          onClick={() => {
                            setRemarksRecord(rec);
                            setRemarksText(rec.remarks || '');
                            setIsRemarksModalOpen(true);
                          }}
                          className="cursor-pointer group flex items-start space-x-1"
                          title="Click to view or edit remarks"
                        >
                          <p className="line-clamp-2 text-[#584E6B] group-hover:text-[#1E182B] leading-relaxed">
                            {rec.remarks || <span className="text-[#8C82A0] italic">Click to add remarks...</span>}
                          </p>
                          <Edit2 className="w-3 h-3 text-[#8C82A0] opacity-0 group-hover:opacity-100 transition shrink-0 mt-0.5" />
                        </div>
                      </td>

                      {/* Last Updated Column */}
                      <td className="py-3.5 px-4 whitespace-nowrap">
                        <div className="flex items-center space-x-1.5 text-[11px] text-[#584E6B]">
                          <History className="w-3.5 h-3.5 text-[#8C82A0]" />
                          <span>{formatDateTime(rec.updated_at || rec.created_at)}</span>
                        </div>
                        {isRecordUpdated(rec) && (
                          <span className="inline-block mt-0.5 px-1.5 py-0.2 text-[9px] font-bold bg-[#EFEBF8] text-[#6B46C1] rounded border border-[#D8BFD8]">
                            Updated
                          </span>
                        )}
                      </td>

                      {/* Visibility Badge */}
                      <td className="py-3.5 px-4 whitespace-nowrap">
                        <span className={`inline-flex items-center space-x-1 px-2 py-0.5 rounded-full text-[10px] font-bold ${rec.visibility === 'me'
                            ? 'bg-amber-50 text-amber-800 border border-amber-200'
                            : rec.visibility === 'manager'
                              ? 'bg-blue-50 text-blue-800 border border-blue-200'
                              : 'bg-emerald-50 text-emerald-800 border border-emerald-200'
                          }`}>
                          {rec.visibility === 'me' && <Lock className="w-2.5 h-2.5" />}
                          {rec.visibility === 'manager' && <Users className="w-2.5 h-2.5" />}
                          {rec.visibility === 'all' && <Globe className="w-2.5 h-2.5" />}
                          <span className="capitalize">{rec.visibility === 'me' ? 'Private' : rec.visibility}</span>
                        </span>
                      </td>

                      {/* Actions */}
                      <td className="py-3.5 px-4 text-right whitespace-nowrap space-x-2">
                        <button
                          onClick={() => handleOpenEdit(rec)}
                          className="text-[#584E6B] hover:text-[#6B46C1] p-1 transition cursor-pointer"
                          title="Edit details"
                        >
                          <Edit2 className="w-4 h-4" />
                        </button>
                        {canDeleteRecord(rec) && (
                          <button
                            onClick={() => handleDelete(rec.id)}
                            className="text-[#584E6B] hover:text-red-600 p-1 transition cursor-pointer"
                            title="Delete CRM record"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        )}
                      </td>
                      {canDeleteRecords && (
                        <td className="py-3.5 px-3 text-center">
                          {canDeleteRecord(rec) ? (
                            <input
                              type="checkbox"
                              checked={selectedIds.includes(rec.id)}
                              onChange={() => toggleSelectOne(rec.id)}
                              className="w-3.5 h-3.5 rounded border-[#D8BFD8] text-[#6B46C1] focus:ring-[#6B46C1] cursor-pointer"
                              aria-label={`Select ${rec.company_name} for deletion`}
                            />
                          ) : (
                            <span className="text-[#8C82A0] text-[10px]" title="Not permitted to delete">—</span>
                          )}
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination Footer */}
        {!loading && total > 0 && (
          <div className="px-4 py-3 bg-[#FAF9FD] border-t border-[#E2DEEC] flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs text-[#584E6B]">
            <div className="flex items-center space-x-3">
              <span>
                Showing <span className="font-bold text-[#1E182B]">{(page - 1) * limit + 1}</span>–
                <span className="font-bold text-[#1E182B]">{Math.min(page * limit, total)}</span> of{' '}
                <span className="font-bold text-[#1E182B]">{total}</span> opportunities
              </span>
              <div className="flex items-center space-x-1.5">
                <label htmlFor="crm-page-size" className="text-[11px] text-[#8C82A0]">Rows:</label>
                <select
                  id="crm-page-size"
                  value={limit}
                  onChange={(e) => {
                    setLimit(Number(e.target.value));
                    setPage(1);
                  }}
                  className="bg-white border border-[#E2DEEC] rounded-lg px-2 py-1 text-xs font-semibold text-[#1E182B] outline-none focus:border-[#6B46C1]"
                >
                  <option value={25}>25</option>
                  <option value={50}>50</option>
                  <option value={100}>100</option>
                </select>
              </div>
            </div>

            <div className="flex items-center space-x-2">
              <button
                type="button"
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={page <= 1}
                className="inline-flex items-center space-x-1 px-3 py-1.5 rounded-lg border border-[#E2DEEC] bg-white text-xs font-semibold text-[#1E182B] hover:bg-[#EFEBF8] disabled:opacity-40 disabled:cursor-not-allowed transition cursor-pointer"
              >
                <ChevronLeft className="w-3.5 h-3.5" />
                <span>Previous</span>
              </button>
              <span className="px-2 font-semibold text-[#1E182B]">
                Page {page} of {totalPages}
              </span>
              <button
                type="button"
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                disabled={page >= totalPages}
                className="inline-flex items-center space-x-1 px-3 py-1.5 rounded-lg border border-[#E2DEEC] bg-white text-xs font-semibold text-[#1E182B] hover:bg-[#EFEBF8] disabled:opacity-40 disabled:cursor-not-allowed transition cursor-pointer"
              >
                <span>Next</span>
                <ChevronRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        )}
      </div>

      {/* 4. CREATE / EDIT RECORD MODAL */}
      {isModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-xs animate-in fade-in duration-150">
          <div className="bg-white rounded-2xl max-w-lg w-full p-6 shadow-2xl border border-[#E2DEEC] relative max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between pb-3 border-b border-[#E2DEEC]">
              <div className="flex items-center space-x-2">
                <Building2 className="w-5 h-5 text-[#6B46C1]" />
                <h3 className="text-base font-bold text-[#1E182B]">
                  {editingRecord ? 'Edit CRM Record' : 'Add New CRM Record'}
                </h3>
              </div>
              <button
                onClick={() => setIsModalOpen(false)}
                className="text-[#8C82A0] hover:text-[#1E182B] p-1 cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleSubmitForm} className="space-y-4 mt-4 text-xs">
              <div>
                <label className="block font-semibold text-[#1E182B] mb-1">Company / Authority Name *</label>
                <input
                  type="text"
                  required
                  value={formData.company_name}
                  onChange={(e) => setFormData({ ...formData, company_name: e.target.value })}
                  placeholder="e.g. Western Railway, NHM, Indian Oil"
                  className="w-full bg-[#FAF9FD] border border-[#E2DEEC] rounded-lg px-3 py-2 text-[#1E182B] outline-none focus:border-[#6B46C1] focus:bg-white"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="block font-semibold text-[#1E182B] mb-1">Bidding Stage</label>
                  <select
                    value={formData.bidding_status}
                    onChange={(e) => setFormData({ ...formData, bidding_status: e.target.value })}
                    className="w-full bg-[#FAF9FD] border border-[#E2DEEC] rounded-lg px-3 py-2 text-[#1E182B] outline-none focus:border-[#6B46C1] focus:bg-white font-medium"
                  >
                    <option value="Reviewing">📋 Reviewing</option>
                    <option value="Bidding">⚡ Bidding</option>
                    <option value="Bidded">✅ Bidded</option>
                    <option value="Rejected">❌ Rejected</option>
                  </select>
                </div>

                <div>
                  <label className="block font-semibold text-[#1E182B] mb-1">Status (Interest)</label>
                  <select
                    value={formData.lead_status}
                    onChange={(e) => setFormData({ ...formData, lead_status: e.target.value })}
                    className="w-full bg-[#FAF9FD] border border-[#E2DEEC] rounded-lg px-3 py-2 text-[#1E182B] outline-none focus:border-[#6B46C1] focus:bg-white font-medium"
                  >
                    <option value="Hot">🔥 Hot (High Interest)</option>
                    <option value="Warm">⚡ Warm (Discussion)</option>
                    <option value="Cold">❄️ Cold (Delayed)</option>
                  </select>
                </div>

                <div>
                  <label className="block font-semibold text-[#1E182B] mb-1">Visibility Level</label>
                  <select
                    value={formData.visibility}
                    onChange={(e) => setFormData({ ...formData, visibility: e.target.value })}
                    className="w-full bg-[#FAF9FD] border border-[#E2DEEC] rounded-lg px-3 py-2 text-[#1E182B] outline-none focus:border-[#6B46C1] focus:bg-white font-medium"
                  >
                    <option value="all">🌐 All Members</option>
                    <option value="manager">👥 Managers & Admin</option>
                    <option value="me">🔒 Private (Only Me)</option>
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block font-semibold text-[#1E182B] mb-1">Tender End Date</label>
                  <input
                    type="text"
                    value={formData.tender_end_date}
                    onChange={(e) => setFormData({ ...formData, tender_end_date: e.target.value })}
                    placeholder="e.g. 15-12-2026 or 15 Dec"
                    className="w-full bg-[#FAF9FD] border border-[#E2DEEC] rounded-lg px-3 py-2 text-[#1E182B] outline-none focus:border-[#6B46C1] focus:bg-white"
                  />
                </div>

                <div>
                  <label className="block font-semibold text-[#1E182B] mb-1">LinkedIn Profile URL</label>
                  <input
                    type="url"
                    value={formData.linkedin_url}
                    onChange={(e) => setFormData({ ...formData, linkedin_url: e.target.value })}
                    placeholder="e.g. https://linkedin.com/in/..."
                    className="w-full bg-[#FAF9FD] border border-[#E2DEEC] rounded-lg px-3 py-2 text-[#1E182B] outline-none focus:border-[#6B46C1] focus:bg-white"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block font-semibold text-[#1E182B] mb-1">Client Name</label>
                  <input
                    type="text"
                    value={formData.client_name}
                    onChange={(e) => setFormData({ ...formData, client_name: e.target.value })}
                    placeholder="e.g. Rajesh Sharma"
                    className="w-full bg-[#FAF9FD] border border-[#E2DEEC] rounded-lg px-3 py-2 text-[#1E182B] outline-none focus:border-[#6B46C1] focus:bg-white"
                  />
                </div>

                <div>
                  <label className="block font-semibold text-[#1E182B] mb-1">Designation</label>
                  <input
                    type="text"
                    value={formData.client_designation}
                    onChange={(e) => setFormData({ ...formData, client_designation: e.target.value })}
                    placeholder="e.g. Superintending Engineer"
                    className="w-full bg-[#FAF9FD] border border-[#E2DEEC] rounded-lg px-3 py-2 text-[#1E182B] outline-none focus:border-[#6B46C1] focus:bg-white"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block font-semibold text-[#1E182B] mb-1">Phone Number</label>
                  <input
                    type="text"
                    value={formData.client_phone}
                    onChange={(e) => setFormData({ ...formData, client_phone: e.target.value })}
                    placeholder="e.g. +91 98765 43210"
                    className="w-full bg-[#FAF9FD] border border-[#E2DEEC] rounded-lg px-3 py-2 text-[#1E182B] outline-none focus:border-[#6B46C1] focus:bg-white"
                  />
                </div>

                <div>
                  <label className="block font-semibold text-[#1E182B] mb-1">Email ID</label>
                  <input
                    type="email"
                    value={formData.client_email}
                    onChange={(e) => setFormData({ ...formData, client_email: e.target.value })}
                    placeholder="e.g. r.sharma@gov.in"
                    className="w-full bg-[#FAF9FD] border border-[#E2DEEC] rounded-lg px-3 py-2 text-[#1E182B] outline-none focus:border-[#6B46C1] focus:bg-white"
                  />
                </div>
              </div>

              <div>
                <label className="block font-semibold text-[#1E182B] mb-1">Remarks (What was the conversation?)</label>
                <textarea
                  rows={4}
                  value={formData.remarks}
                  onChange={(e) => setFormData({ ...formData, remarks: e.target.value })}
                  placeholder="Record call discussions, technical queries, pre-bid meeting points..."
                  className="w-full bg-[#FAF9FD] border border-[#E2DEEC] rounded-lg p-3 text-[#1E182B] outline-none focus:border-[#6B46C1] focus:bg-white leading-relaxed"
                />
              </div>

              <div className="pt-3 flex justify-end space-x-2 border-t border-[#E2DEEC]">
                <button
                  type="button"
                  onClick={() => setIsModalOpen(false)}
                  className="px-4 py-2 border border-[#E2DEEC] rounded-lg text-[#584E6B] font-semibold hover:bg-slate-50 cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={modalSubmitting}
                  className="px-5 py-2 bg-[#6B46C1] hover:bg-[#553C9A] text-white font-semibold rounded-lg shadow-sm cursor-pointer disabled:opacity-50"
                >
                  {modalSubmitting ? 'Saving...' : editingRecord ? 'Update Record' : 'Save Record'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* 5. REMARKS POPUP MODAL */}
      {isRemarksModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-xs animate-in fade-in duration-150">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-2xl border border-[#E2DEEC] relative">
            <div className="flex items-center justify-between pb-3 border-b border-[#E2DEEC]">
              <div className="flex items-center space-x-2">
                <MessageSquare className="w-4 h-4 text-[#6B46C1]" />
                <h3 className="text-sm font-bold text-[#1E182B]">
                  Discussion & Remarks: {remarksRecord?.company_name}
                </h3>
              </div>
              <button
                onClick={() => setIsRemarksModalOpen(false)}
                className="text-[#8C82A0] hover:text-[#1E182B] p-1 cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="mt-4 space-y-3">
              <label className="block text-xs font-semibold text-[#1E182B]">
                Conversation Log
              </label>
              <textarea
                rows={5}
                value={remarksText}
                onChange={(e) => setRemarksText(e.target.value)}
                placeholder="Log discussion points, customer feedback, next meeting date..."
                className="w-full bg-[#FAF9FD] border border-[#E2DEEC] rounded-xl p-3 text-xs text-[#1E182B] outline-none focus:border-[#6B46C1] focus:bg-white leading-relaxed"
              />
            </div>

            <div className="mt-4 pt-3 flex justify-end space-x-2 border-t border-[#E2DEEC]">
              <button
                onClick={() => setIsRemarksModalOpen(false)}
                className="px-3.5 py-1.5 border border-[#E2DEEC] rounded-lg text-xs font-semibold text-[#584E6B] hover:bg-slate-50 cursor-pointer"
              >
                Cancel
              </button>
              <button
                onClick={handleSaveRemarks}
                className="px-4 py-1.5 bg-[#6B46C1] hover:bg-[#553C9A] text-white text-xs font-semibold rounded-lg shadow-sm cursor-pointer"
              >
                Save Remarks
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 6. BULK IMPORT MODAL */}
      {isImportModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-xs animate-in fade-in duration-150">
          <div className="bg-white rounded-2xl max-w-lg w-full p-6 shadow-2xl border border-[#E2DEEC] relative">
            <div className="flex items-center justify-between pb-3 border-b border-[#E2DEEC]">
              <div className="flex items-center space-x-2">
                <FileSpreadsheet className="w-5 h-5 text-[#6B46C1]" />
                <h3 className="text-base font-bold text-[#1E182B]">
                  Bulk Import Leads from Excel / CSV
                </h3>
              </div>
              <button
                onClick={() => {
                  setIsImportModalOpen(false);
                  setSelectedFile(null);
                  setImportFeedback(null);
                }}
                className="text-[#8C82A0] hover:text-[#1E182B] p-1 cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="space-y-4 mt-4">
              {/* Info banner about visibility and audit */}
              <div className="bg-[#FAF9FD] p-3.5 rounded-xl border border-[#E2DEEC] text-xs space-y-2">
                <div className="flex items-start space-x-2 text-[#1E182B] font-semibold">
                  <Globe className="w-4 h-4 text-[#6B46C1] shrink-0 mt-0.5" />
                  <span>Visibility set to <strong className="text-[#6B46C1]">All Members</strong> automatically.</span>
                </div>
                <p className="text-[#584E6B] text-[11px] leading-relaxed">
                  Every uploaded lead is saved with visibility <code className="bg-white px-1.5 py-0.5 rounded border border-[#E2DEEC] font-semibold text-[#6B46C1]">all</code> so your entire bidding team can collaborate. The action will be logged in the system Audit Trail.
                </p>
              </div>

              {/* Supported Columns overview */}
              <div className="bg-slate-50 p-3 rounded-xl border border-slate-200 text-[11px] text-[#584E6B]">
                <div className="font-semibold text-[#1E182B] mb-1.5">Expected Spreadsheet Headers:</div>
                <div className="flex flex-wrap gap-1 font-mono text-[10px] text-slate-700">
                  {['Sr No', 'Date', 'Status', 'Bidding Status', 'Tender End Date', 'Client', 'Name', 'Number', 'Remarks', 'Designation', 'Email ID', 'LinkedIn'].map((col) => (
                    <span key={col} className="bg-white px-1.5 py-0.5 rounded border border-slate-200 font-semibold">
                      {col}
                    </span>
                  ))}
                </div>
              </div>

              {/* Download Template Link */}
              <div className="flex items-center justify-between text-xs pt-1">
                <span className="text-[#584E6B]">Need the exact template?</span>
                <a
                  href="/api/v1/crm-records/template"
                  download="CRM_Leads_Import_Template.xlsx"
                  className="inline-flex items-center space-x-1.5 text-[#6B46C1] hover:text-[#553C9A] font-semibold hover:underline"
                >
                  <Download className="w-3.5 h-3.5" />
                  <span>Download Sample Template</span>
                </a>
              </div>

              {/* File Dropzone */}
              <form onSubmit={handleImportSubmit} className="space-y-4">
                <div className="border-2 border-dashed border-[#D8BFD8] hover:border-[#6B46C1] transition rounded-2xl p-6 text-center bg-[#FAF9FD]/60">
                  <input
                    type="file"
                    id="crm-file-upload"
                    accept=".xlsx,.xls,.csv"
                    className="hidden"
                    onChange={(e) => {
                      if (e.target.files && e.target.files[0]) {
                        setSelectedFile(e.target.files[0]);
                        setImportFeedback(null);
                      }
                    }}
                  />
                  <label htmlFor="crm-file-upload" className="cursor-pointer block space-y-2">
                    <Upload className="w-8 h-8 text-[#6B46C1] mx-auto opacity-80" />
                    <div className="text-xs font-semibold text-[#1E182B]">
                      {selectedFile ? (
                        <span className="text-[#6B46C1] font-bold">{selectedFile.name}</span>
                      ) : (
                        <span>Click to choose file or drag & drop</span>
                      )}
                    </div>
                    <div className="text-[11px] text-[#8C82A0]">
                      Supports Excel (.xlsx, .xls) and CSV (.csv)
                    </div>
                  </label>
                </div>

                {/* Feedback */}
                {importFeedback && (
                  <div className={`p-3 rounded-xl border text-xs flex items-start space-x-2 ${importFeedback.type === 'success'
                      ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
                      : 'bg-red-50 border-red-200 text-red-800'
                    }`}>
                    {importFeedback.type === 'success' ? (
                      <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5 text-emerald-600" />
                    ) : (
                      <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-red-600" />
                    )}
                    <span className="leading-relaxed font-medium">{importFeedback.message}</span>
                  </div>
                )}

                {/* Footer Buttons */}
                <div className="pt-3 flex justify-end space-x-2 border-t border-[#E2DEEC]">
                  <button
                    type="button"
                    onClick={() => {
                      setIsImportModalOpen(false);
                      setSelectedFile(null);
                      setImportFeedback(null);
                    }}
                    className="px-4 py-2 border border-[#E2DEEC] rounded-lg text-xs font-semibold text-[#584E6B] hover:bg-slate-50 cursor-pointer"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={!selectedFile || isImporting}
                    className="inline-flex items-center space-x-1.5 px-5 py-2 bg-[#6B46C1] hover:bg-[#553C9A] text-white text-xs font-semibold rounded-lg shadow-sm cursor-pointer disabled:opacity-50"
                  >
                    {isImporting ? (
                      <>
                        <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                        <span>Importing Leads...</span>
                      </>
                    ) : (
                      <>
                        <Upload className="w-3.5 h-3.5" />
                        <span>Upload & Import</span>
                      </>
                    )}
                  </button>
                </div>
              </form>
            </div>
          </div>
        </div>
      )}

    </div>
  );
};
