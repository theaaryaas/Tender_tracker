import React, { useState, useEffect } from 'react';
import { createPortal } from 'react-dom';
import {
  X,
  ExternalLink,
  Mail,
  Copy,
  Check,
  Flame,
  Globe,
  RefreshCw,
  Sparkles,
  Send,
  FileText,
  Edit2,
  ShieldCheck,
  Clock,
} from 'lucide-react';
import { contactsApi } from '../../utils/api';

export const CompanyContactDrawer = ({
  company,
  isOpen,
  onClose,
  onOpenTender,
  onOpenEdit,
  onRefreshContacts,
  showNotification,
}) => {
  const [selectedEmail, setSelectedEmail] = useState(null);
  const [selectedRole, setSelectedRole] = useState(null);
  const [selectedTenderId, setSelectedTenderId] = useState(null);
  const [copiedId, setCopiedId] = useState(null);
  const [draftingEmail, setDraftingEmail] = useState(false);
  const [emailDraft, setEmailDraft] = useState(null);
  const [draftError, setDraftError] = useState(null);
  const [findingWebsite, setFindingWebsite] = useState(false);
  const [pushingCrm, setPushingCrm] = useState(false);

  useEffect(() => {
    if (company) {
      setSelectedEmail(company.email || (company.all_emails && company.all_emails[0]) || null);
      setSelectedRole(company.primary_detail?.role || 'Procurement / Buyer Officer');
      setSelectedTenderId(
        company.primary_tender_id ||
        (company.tender_ids && company.tender_ids[0]) ||
        null
      );
      setEmailDraft(null);
      setDraftError(null);
    }
  }, [company?.id, company?.email]);

  if (!isOpen || !company) return null;

  const handleCopy = async (text, key) => {
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(key);
      setTimeout(() => setCopiedId(null), 1500);
      showNotification('Copied to clipboard', 'success');
    } catch {
      // ignore
    }
  };

  // Build unified contact entries across primary + officer/website emails
  const contactEntries = [];
  const seen = new Set();
  if (company.email) {
    seen.add(company.email.toLowerCase());
    contactEntries.push({
      email: company.email,
      role: company.primary_detail?.role || company.email_source || 'Primary Contact',
      org_unit: company.primary_detail?.org_unit || company.company_name,
      tender_id: company.primary_detail?.tender_id || company.primary_tender_id,
      doc_url: company.primary_detail?.doc_url,
      source_type: company.primary_detail?.source_type || (company.email_source === 'Official Website' ? 'website' : 'pdf'),
    });
  }
  for (const off of company.officer_details || []) {
    const em = (typeof off === 'string' ? off : off.email || '').toLowerCase();
    if (!em || seen.has(em)) continue;
    seen.add(em);
    contactEntries.push({
      email: em,
      role: off.role || 'Officer Contact',
      org_unit: off.org_unit || company.company_name,
      tender_id: off.tender_id,
      doc_url: off.doc_url,
      source_type: off.source_type || 'pdf',
    });
  }

  const handleDraftEmail = async () => {
    setDraftingEmail(true);
    setDraftError(null);
    try {
      const res = await contactsApi.draftEmail({
        company_name: company.company_name,
        recipient_email: selectedEmail || undefined,
        recipient_role: selectedRole || undefined,
        tender_id: selectedTenderId || undefined,
        tender_title: company.latest_tender_title || undefined,
        portals: company.portals || [],
        tone: 'professional',
      });
      setEmailDraft(res.data);
    } catch (err) {
      setDraftError(err.response?.data?.detail || 'Could not draft email with Ollama');
    } finally {
      setDraftingEmail(false);
    }
  };

  const handleFindWebsiteEmails = async () => {
    setFindingWebsite(true);
    try {
      const res = await contactsApi.findWebsiteEmails(company.company_name);
      showNotification(res.data.message || 'Website lookup completed', res.data.emails_found > 0 ? 'success' : 'info');
      await onRefreshContacts(company.company_name);
    } catch (err) {
      showNotification(err.response?.data?.detail || 'Website email lookup failed', 'error');
    } finally {
      setFindingWebsite(false);
    }
  };

  const handlePushToCrm = async () => {
    setPushingCrm(true);
    try {
      const res = await contactsApi.pushToCrm({
        company_name: company.company_name,
        email: selectedEmail || company.email || undefined,
        role: selectedRole || undefined,
        tender_id: selectedTenderId || undefined,
        lead_status: 'Warm',
        remarks: emailDraft ? `Draft Subject: ${emailDraft.subject}\n${emailDraft.body}` : undefined,
      });
      showNotification(res.data.message || 'Pushed to Bidding CRM', 'success');
    } catch (err) {
      showNotification(err.response?.data?.detail || 'Failed to push to Bidding CRM', 'error');
    } finally {
      setPushingCrm(false);
    }
  };

  return createPortal(
    <div className="fixed inset-0 z-[70] flex justify-end bg-[#141021]/60 backdrop-blur-xs" onClick={onClose}>
      <div
        className="w-full max-w-2xl bg-white h-full shadow-2xl border-l border-[#E2DEEC] flex flex-col overflow-hidden animate-in slide-in-from-right duration-200"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="px-5 py-4 border-b border-[#E2DEEC] bg-[#FAF9FD] flex items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h3 className="text-base font-bold text-[#1E182B] truncate">{company.company_name}</h3>
              {company.sector && (
                <span
                  className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                    company.sector === 'Government / PSU'
                      ? 'bg-sky-50 text-sky-800 border-sky-200'
                      : 'bg-slate-50 text-slate-700 border-slate-200'
                  }`}
                >
                  {company.sector === 'Government / PSU' ? 'Govt / PSU' : 'Private'}
                </span>
              )}
              <span className="px-2 py-0.5 rounded-full text-[11px] font-bold bg-[#E6E6FA] text-[#553C9A] border border-[#D8BFD8]">
                {company.tender_count} {company.tender_count === 1 ? 'Bid' : 'Bids'}
              </span>
            </div>
            <div className="flex items-center gap-3 text-xs text-[#6B6380] mt-1 flex-wrap">
              {company.website_url && (
                <a
                  href={company.website_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-[#6B46C1] font-medium hover:underline"
                >
                  <Globe className="w-3 h-3" />
                  <span>{company.website_domain || company.website_url}</span>
                  <ExternalLink className="w-3 h-3" />
                </a>
              )}
              {company.latest_closing_date && (
                <span className="inline-flex items-center gap-1">
                  <Clock className="w-3 h-3" />
                  Latest Deadline: {company.latest_closing_date}
                </span>
              )}
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-xl text-[#6B6380] hover:bg-[#EFEBF7] hover:text-[#1E182B] cursor-pointer"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {/* Quick Action Bar */}
          <div className="flex flex-wrap items-center justify-between gap-2 bg-[#FAF9FD] p-3 rounded-xl border border-[#E2DEEC]">
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={handleFindWebsiteEmails}
                disabled={findingWebsite}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-[#F3EFFB] text-[#553C9A] border border-[#D8BFD8] hover:bg-[#E9E2F8] disabled:opacity-50 cursor-pointer"
                title="Resolve official website and crawl /who-is-who, /directory, and /contact pages"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${findingWebsite ? 'animate-spin' : ''}`} />
                <span>{findingWebsite ? 'Searching Website...' : 'Find Website Emails'}</span>
              </button>

              <button
                type="button"
                onClick={() => onOpenEdit(company)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-white text-[#584E6B] border border-[#E2DEEC] hover:border-[#6B46C1] cursor-pointer"
              >
                <Edit2 className="w-3.5 h-3.5" />
                <span>Edit Email</span>
              </button>
            </div>

            <button
              type="button"
              onClick={handlePushToCrm}
              disabled={pushingCrm}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold bg-[#6B46C1] hover:bg-[#553C9A] text-white disabled:opacity-50 cursor-pointer"
            >
              <Flame className="w-3.5 h-3.5" />
              <span>{pushingCrm ? 'Sending...' : 'Send to Bidding CRM'}</span>
            </button>
          </div>

          {/* All Contacts & Emails */}
          <div className="rounded-2xl border border-[#E2DEEC] p-4 space-y-3">
            <div className="flex items-center justify-between">
              <h4 className="text-xs font-bold uppercase tracking-wider text-[#553C9A] flex items-center gap-1.5">
                <Mail className="w-4 h-4" />
                <span>Discovered Contacts &amp; Emails ({contactEntries.length})</span>
              </h4>
              <span className="text-[11px] text-[#6B6380]">Click a contact to target email &amp; CRM</span>
            </div>

            {contactEntries.length === 0 ? (
              <p className="text-xs text-[#6B6380] py-3 text-center">
                No emails extracted yet. Click <strong>Find Website Emails</strong> above or <strong>Extract Emails</strong> from tender notices.
              </p>
            ) : (
              <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
                {contactEntries.map((item) => {
                  const isSelected = selectedEmail && selectedEmail.toLowerCase() === item.email.toLowerCase();
                  return (
                    <div
                      key={item.email}
                      onClick={() => {
                        setSelectedEmail(item.email);
                        setSelectedRole(item.role);
                        if (item.tender_id) setSelectedTenderId(item.tender_id);
                      }}
                      className={`p-3 rounded-xl border transition cursor-pointer ${
                        isSelected
                          ? 'bg-[#F8F5FF] border-[#6B46C1]'
                          : 'bg-[#FAF9FD] border-[#E2DEEC] hover:border-[#B794F4]'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="text-xs font-mono font-bold text-[#1E182B]">{item.email}</span>
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                handleCopy(item.email, `em-${item.email}`);
                              }}
                              className="p-0.5 rounded hover:bg-[#E2DEEC] text-[#6B46C1]"
                              title="Copy email"
                            >
                              {copiedId === `em-${item.email}` ? (
                                <Check className="w-3 h-3 text-emerald-600" />
                              ) : (
                                <Copy className="w-3 h-3" />
                              )}
                            </button>
                          </div>
                          <div className="text-[11px] text-[#553C9A] font-medium mt-0.5">
                            {item.role} {item.org_unit && item.org_unit !== company.company_name ? `• ${item.org_unit}` : ''}
                          </div>
                        </div>

                        <span
                          className={`shrink-0 inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                            item.source_type === 'website'
                              ? 'bg-sky-50 text-sky-800 border-sky-200'
                              : 'bg-emerald-50 text-emerald-800 border-emerald-200'
                          }`}
                        >
                          <ShieldCheck className="w-3 h-3" />
                          <span>{item.source_type === 'website' ? 'Official Website' : 'Notice PDF'}</span>
                        </span>
                      </div>

                      {(item.tender_id || item.doc_url) && (
                        <div className="flex items-center gap-3 mt-1.5 text-[11px] text-[#6B6380] flex-wrap">
                          {item.tender_id && (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                onOpenTender({ tender_id: item.tender_id });
                              }}
                              className="inline-flex items-center gap-1 font-mono text-[#6B46C1] hover:underline cursor-pointer"
                            >
                              <FileText className="w-3 h-3" />
                              <span>{item.tender_id}</span>
                            </button>
                          )}
                          {item.doc_url && (
                            <a
                              href={item.doc_url}
                              target="_blank"
                              rel="noreferrer"
                              onClick={(e) => e.stopPropagation()}
                              className="inline-flex items-center gap-1 hover:underline"
                            >
                              <ExternalLink className="w-3 h-3" />
                              <span>Source</span>
                            </a>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* AI Cold Email Writer (Ollama) */}
          <div className="rounded-2xl border border-[#E2DEEC] p-4 space-y-3">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <h4 className="text-xs font-bold uppercase tracking-wider text-[#553C9A] flex items-center gap-1.5">
                <Send className="w-4 h-4" />
                <span>AI Cold Email Writer (Ollama)</span>
              </h4>
              <button
                type="button"
                onClick={handleDraftEmail}
                disabled={draftingEmail}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold bg-[#6B46C1] hover:bg-[#553C9A] text-white disabled:opacity-50 cursor-pointer"
              >
                <Sparkles className={`w-3.5 h-3.5 ${draftingEmail ? 'animate-spin' : ''}`} />
                <span>{draftingEmail ? 'Drafting...' : emailDraft ? 'Regenerate Email' : 'Draft Cold Email'}</span>
              </button>
            </div>

            {draftError && (
              <div className="text-xs text-rose-700 bg-rose-50 border border-rose-200 rounded-xl p-2.5">
                {draftError}
              </div>
            )}

            {emailDraft ? (
              <div className="space-y-2.5 bg-[#FAF9FD] p-3.5 rounded-xl border border-[#D8BFD8]">
                <div className="flex items-center justify-between gap-2 text-xs flex-wrap">
                  <span className="font-semibold text-[#5B5370]">
                    To: <span className="font-mono text-[#1E182B]">{emailDraft.recipient_email || selectedEmail || 'Select a contact above'}</span>
                  </span>
                  <button
                    type="button"
                    onClick={() => handleCopy(`Subject: ${emailDraft.subject}\n\n${emailDraft.body}`, 'full-email')}
                    className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#6B46C1] hover:underline cursor-pointer"
                  >
                    {copiedId === 'full-email' ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                    <span>{copiedId === 'full-email' ? 'Copied' : 'Copy Email'}</span>
                  </button>
                </div>
                <div className="text-xs font-bold text-[#1E182B] bg-white px-3 py-2 rounded-lg border border-[#E2DEEC]">
                  Subject: {emailDraft.subject}
                </div>
                <pre className="text-xs text-[#1E182B] bg-white px-3 py-2.5 rounded-lg border border-[#E2DEEC] whitespace-pre-wrap font-sans leading-relaxed">
                  {emailDraft.body}
                </pre>
              </div>
            ) : (
              <p className="text-xs text-[#6B6380]">
                Select any contact above and click <strong>Draft Cold Email</strong> to generate an outreach email referencing {selectedTenderId || 'this organisation\'s active tenders'} and signed off by Rishabh Sharma.
              </p>
            )}
          </div>

          {/* Linked Tenders */}
          {company.tenders_info && company.tenders_info.length > 0 && (
            <div className="rounded-2xl border border-[#E2DEEC] p-4 space-y-2.5">
              <h4 className="text-xs font-bold uppercase tracking-wider text-[#553C9A] flex items-center gap-1.5">
                <FileText className="w-4 h-4" />
                <span>Linked Tenders ({company.tenders_info.length})</span>
              </h4>
              <div className="space-y-2 max-h-52 overflow-y-auto pr-1">
                {company.tenders_info.slice(0, 10).map((t) => (
                  <div
                    key={t.tender_id}
                    onClick={() => onOpenTender({ tender_id: t.tender_id })}
                    className="p-2.5 rounded-xl bg-[#FAF9FD] border border-[#E2DEEC] hover:border-[#6B46C1] cursor-pointer transition"
                  >
                    <div className="flex items-center justify-between gap-2 text-[11px]">
                      <span className="font-mono font-bold text-[#6B46C1]">{t.tender_id}</span>
                      <span className="text-[#6B6380]">{t.portal} • {t.closing_date}</span>
                    </div>
                    <p className="text-xs text-[#1E182B] line-clamp-1 mt-0.5">{t.title}</p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>,
    document.body
  );
};
