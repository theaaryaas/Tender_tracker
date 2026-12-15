import React, { useState, useEffect } from 'react';
import { createPortal } from 'react-dom';
import {
  X,
  ExternalLink,
  Bot,
  Mail,
  UserPlus,
  Copy,
  Check,
  Flame,
  ShieldCheck,
  AlertCircle,
  RefreshCw,
  Linkedin,
  Phone,
  Sparkles,
  Trash2,
  Send,
} from 'lucide-react';
import { targetCompanyApi } from '../../utils/api';

export const TargetCompanyDrawer = ({
  company,
  isOpen,
  onClose,
  onAnalyzeCompany,
  onUpdateCompany,
  onAddPerson,
  onPushToCrm,
  onDeleteCompany,
}) => {
  const [copiedId, setCopiedId] = useState(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [pushingCrm, setPushingCrm] = useState(false);
  const [selectedPersonId, setSelectedPersonId] = useState(null);
  const [draftingEmail, setDraftingEmail] = useState(false);
  const [emailDraft, setEmailDraft] = useState(null);
  const [draftError, setDraftError] = useState(null);
  const [showAddPerson, setShowAddPerson] = useState(false);
  const [newPerson, setNewPerson] = useState({
    full_name: '',
    designation: '',
    email: '',
    phone: '',
    linkedin_url: '',
  });

  useEffect(() => {
    if (company?.people?.length) {
      const personal = company.people.find((p) => p.email_type === 'personal');
      setSelectedPersonId((personal || company.people[0]).id);
    } else {
      setSelectedPersonId(null);
    }
    setShowAddPerson(false);
    setEmailDraft(null);
    setDraftError(null);
  }, [company?.id]);

  if (!isOpen || !company) return null;

  const handleCopy = async (text, key) => {
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(key);
      setTimeout(() => setCopiedId(null), 1500);
    } catch {
      // ignore clipboard errors
    }
  };

  const handleAnalyze = async () => {
    setAnalyzing(true);
    try {
      await onAnalyzeCompany(company.id);
    } finally {
      setAnalyzing(false);
    }
  };

  const handleAddPersonSubmit = async (e) => {
    e.preventDefault();
    if (!newPerson.email.trim()) return;
    await onAddPerson(company.id, newPerson);
    setNewPerson({ full_name: '', designation: '', email: '', phone: '', linkedin_url: '' });
    setShowAddPerson(false);
  };

  const handlePushCrm = async () => {
    setPushingCrm(true);
    try {
      await onPushToCrm(company.id, selectedPersonId);
    } finally {
      setPushingCrm(false);
    }
  };

  const handleDraftEmail = async () => {
    setDraftingEmail(true);
    setDraftError(null);
    try {
      const res = await targetCompanyApi.draftEmail(company.id, {
        person_id: selectedPersonId || undefined,
        tone: 'professional',
      });
      setEmailDraft(res.data);
    } catch (err) {
      setDraftError(err.response?.data?.detail || 'Could not draft email with Ollama');
    } finally {
      setDraftingEmail(false);
    }
  };

  const scoreColor =
    company.fit_score == null
      ? 'bg-slate-100 text-slate-700 border-slate-200'
      : company.fit_score >= 70
      ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
      : company.fit_score >= 45
      ? 'bg-amber-50 text-amber-800 border-amber-200'
      : 'bg-rose-50 text-rose-800 border-rose-200';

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
              {/* Fit Score badge commented out per user request
              <span className={`px-2 py-0.5 rounded-full text-[11px] font-bold border ${scoreColor}`}>
                {company.fit_score != null ? `Fit ${company.fit_score}/100` : company.analysis_status}
              </span>
              */}
              {company.analysis_status !== 'Analyzed' && (
                <span className="px-2 py-0.5 rounded-full text-[11px] font-bold border bg-amber-50 text-amber-800 border-amber-200">
                  {company.analysis_status}
                </span>
              )}
            </div>
            <div className="flex items-center gap-3 text-xs text-[#6B6380] mt-1 flex-wrap">
              <a
                href={company.website_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 text-[#6B46C1] font-medium hover:underline"
              >
                <span>{company.domain}</span>
                <ExternalLink className="w-3 h-3" />
              </a>
              {company.location && <span>• {company.location}</span>}
              {company.mx_valid !== null && (
                <span className={company.mx_valid ? 'text-emerald-700 font-medium' : 'text-rose-600'}>
                  • {company.mx_valid ? 'MX Valid' : 'No MX Record'}
                </span>
              )}
              {company.discovery_source && (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-[#F3EFFB] text-[#553C9A] font-semibold">
                  Found via: {company.discovery_source}
                  {company.source_url && (
                    <a
                      href={company.source_url}
                      target="_blank"
                      rel="noreferrer"
                      className="hover:underline"
                      title={company.source_query || company.source_url}
                    >
                      <ExternalLink className="w-3 h-3" />
                    </a>
                  )}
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
          {/* Status & Quick Actions */}
          <div className="flex flex-wrap items-center justify-between gap-2 bg-[#FAF9FD] p-3 rounded-xl border border-[#E2DEEC]">
            <div className="flex items-center gap-2">
              <span className="text-xs font-semibold text-[#5B5370]">Status:</span>
              <select
                value={company.status}
                onChange={(e) => onUpdateCompany(company.id, { status: e.target.value })}
                className="text-xs font-semibold px-2.5 py-1.5 rounded-lg border border-[#D8BFD8] bg-white text-[#1E182B]"
              >
                <option value="New">New</option>
                <option value="Shortlisted">Shortlisted</option>
                <option value="In CRM">In CRM</option>
                <option value="Ignored">Ignored</option>
              </select>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handleAnalyze}
                disabled={analyzing}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-[#F3EFFB] text-[#553C9A] border border-[#D8BFD8] hover:bg-[#E9E2F8] disabled:opacity-50 cursor-pointer"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${analyzing ? 'animate-spin' : ''}`} />
                <span>{analyzing ? 'Analyzing...' : 'Analyze with Ollama'}</span>
              </button>

              <button
                type="button"
                onClick={handlePushCrm}
                disabled={pushingCrm || company.status === 'In CRM'}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold bg-[#6B46C1] hover:bg-[#553C9A] text-white disabled:opacity-50 cursor-pointer"
              >
                <Flame className="w-3.5 h-3.5" />
                <span>{company.status === 'In CRM' ? 'Already in CRM' : pushingCrm ? 'Sending...' : 'Send to Bidding CRM'}</span>
              </button>
            </div>
          </div>

          {/* Ollama Fit Analysis Card */}
          <div className="rounded-2xl border border-[#E2DEEC] p-4 space-y-3">
            <div className="flex items-center justify-between">
              <h4 className="text-xs font-bold uppercase tracking-wider text-[#553C9A] flex items-center gap-1.5">
                <Bot className="w-4 h-4" />
                <span>Ollama Fit &amp; Pitch Analysis</span>
              </h4>
              {company.ollama_model_used && (
                <span className="text-[11px] font-mono px-2 py-0.5 rounded-full bg-[#F3EFFB] text-[#553C9A]">
                  {company.ollama_model_used}
                </span>
              )}
            </div>

            {company.analysis_status !== 'Analyzed' ? (
              <div className="flex items-start gap-2.5 p-3 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-900">
                <AlertCircle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
                <div>
                  <div className="font-semibold">{company.analysis_status}</div>
                  <div className="text-amber-800 mt-0.5">
                    {company.analysis_error || 'Start Ollama and click "Analyze with Ollama" to score fit and generate a pitch.'}
                  </div>
                </div>
              </div>
            ) : (
              <>
                <div className="flex flex-wrap gap-2">
                  {company.buyer_type && (
                    <span className="px-2.5 py-1 rounded-lg text-xs font-semibold bg-[#FAF9FD] border border-[#E2DEEC] text-[#1E182B]">
                      Buyer: {company.buyer_type}
                    </span>
                  )}
                  {(company.matched_products || []).map((prod, idx) => (
                    <span
                      key={idx}
                      className="px-2.5 py-1 rounded-lg text-xs font-semibold bg-[#F3EFFB] text-[#553C9A] border border-[#D8BFD8]"
                    >
                      {prod}
                    </span>
                  ))}
                </div>

                {company.fit_reason && (
                  <p className="text-xs text-[#3C354D] leading-relaxed">{company.fit_reason}</p>
                )}

                {/* Scoring points breakdown commented out per user request
                {company.score_breakdown && (
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-1">
                    {[
                      { label: 'Buyer Intent', val: company.score_breakdown.intent, max: company.score_breakdown.intent_max || 35, note: company.score_breakdown.intent_note },
                      { label: 'Ollama Fit', val: company.score_breakdown.ai_fit, max: company.score_breakdown.ai_fit_max || 35, note: company.score_breakdown.fit_level },
                      { label: 'India Presence', val: company.score_breakdown.india, max: company.score_breakdown.india_max || 15, note: company.score_breakdown.india_note },
                      { label: 'Contacts', val: company.score_breakdown.contacts, max: company.score_breakdown.contacts_max || 15, note: company.score_breakdown.contacts_note },
                    ].map((part) => (
                      <div key={part.label} className="bg-[#FAF9FD] rounded-xl border border-[#E2DEEC] p-2.5" title={part.note}>
                        <div className="text-[10px] font-semibold text-[#6B6380]">{part.label}</div>
                        <div className="text-sm font-bold font-mono text-[#1E182B] mt-0.5">
                          {part.val}/{part.max}
                        </div>
                        <div className="w-full h-1.5 bg-[#E2DEEC] rounded-full overflow-hidden mt-1">
                          <div
                            className="h-full bg-[#6B46C1]"
                            style={{ width: `${Math.min(100, Math.round((part.val / part.max) * 100))}%` }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                )}
                */}

                {company.pitch_angle && (
                  <div className="bg-[#FAF9FD] rounded-xl border border-[#D8BFD8] p-3 space-y-1.5">
                    <div className="flex items-center justify-between">
                      <span className="text-[11px] font-bold text-[#553C9A] flex items-center gap-1">
                        <Sparkles className="w-3.5 h-3.5" />
                        Recommended Pitch Angle
                      </span>
                      <button
                        type="button"
                        onClick={() => handleCopy(company.pitch_angle, 'pitch')}
                        className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#6B46C1] hover:underline cursor-pointer"
                      >
                        {copiedId === 'pitch' ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                        <span>{copiedId === 'pitch' ? 'Copied' : 'Copy Pitch'}</span>
                      </button>
                    </div>
                    <p className="text-xs text-[#1E182B] font-medium">{company.pitch_angle}</p>
                  </div>
                )}
              </>
            )}
          </div>

          {/* People & Emails Section */}
          <div className="rounded-2xl border border-[#E2DEEC] p-4 space-y-3">
            <div className="flex items-center justify-between">
              <h4 className="text-xs font-bold uppercase tracking-wider text-[#553C9A] flex items-center gap-1.5">
                <Mail className="w-4 h-4" />
                <span>People &amp; Emails ({company.people?.length || 0})</span>
              </h4>
              <button
                type="button"
                onClick={() => setShowAddPerson((v) => !v)}
                className="inline-flex items-center gap-1 text-xs font-semibold text-[#6B46C1] hover:underline cursor-pointer"
              >
                <UserPlus className="w-3.5 h-3.5" />
                <span>Add Contact</span>
              </button>
            </div>

            {showAddPerson && (
              <form onSubmit={handleAddPersonSubmit} className="bg-[#FAF9FD] p-3 rounded-xl border border-[#E2DEEC] space-y-2">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  <input
                    type="text"
                    placeholder="Full Name"
                    value={newPerson.full_name}
                    onChange={(e) => setNewPerson({ ...newPerson, full_name: e.target.value })}
                    className="px-2.5 py-1.5 text-xs rounded-lg border border-[#E2DEEC] bg-white"
                  />
                  <input
                    type="text"
                    placeholder="Designation (e.g. CTO, Procurement)"
                    value={newPerson.designation}
                    onChange={(e) => setNewPerson({ ...newPerson, designation: e.target.value })}
                    className="px-2.5 py-1.5 text-xs rounded-lg border border-[#E2DEEC] bg-white"
                  />
                  <input
                    type="email"
                    required
                    placeholder="Email *"
                    value={newPerson.email}
                    onChange={(e) => setNewPerson({ ...newPerson, email: e.target.value })}
                    className="px-2.5 py-1.5 text-xs rounded-lg border border-[#E2DEEC] bg-white"
                  />
                  <input
                    type="text"
                    placeholder="Phone"
                    value={newPerson.phone}
                    onChange={(e) => setNewPerson({ ...newPerson, phone: e.target.value })}
                    className="px-2.5 py-1.5 text-xs rounded-lg border border-[#E2DEEC] bg-white"
                  />
                </div>
                <div className="flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setShowAddPerson(false)}
                    className="px-3 py-1 text-xs rounded-lg border border-[#E2DEEC] text-[#6B6380] cursor-pointer"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    className="px-3 py-1 text-xs font-semibold rounded-lg bg-[#6B46C1] text-white cursor-pointer"
                  >
                    Save Contact
                  </button>
                </div>
              </form>
            )}

            {!company.people || company.people.length === 0 ? (
              <p className="text-xs text-[#6B6380] py-3 text-center">
                No public emails found on this company&apos;s site yet. You can add one manually above.
              </p>
            ) : (
              <div className="space-y-2">
                {company.people.map((person) => {
                  const isSelected = selectedPersonId === person.id;
                  return (
                    <div
                      key={person.id}
                      onClick={() => setSelectedPersonId(person.id)}
                      className={`p-3 rounded-xl border transition cursor-pointer ${
                        isSelected
                          ? 'bg-[#F8F5FF] border-[#6B46C1]'
                          : 'bg-[#FAF9FD] border-[#E2DEEC] hover:border-[#B794F4]'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="text-xs font-bold text-[#1E182B]">
                              {person.full_name || 'Department / Role Contact'}
                            </span>
                            {person.designation && (
                              <span className="text-[11px] text-[#553C9A] font-medium">
                                • {person.designation}
                              </span>
                            )}
                          </div>
                          <div className="flex items-center gap-2 mt-1 flex-wrap">
                            <span className="text-xs font-mono text-[#1E182B]">{person.email}</span>
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                handleCopy(person.email, `em-${person.id}`);
                              }}
                              className="p-0.5 rounded hover:bg-[#E2DEEC] text-[#6B46C1]"
                              title="Copy email"
                            >
                              {copiedId === `em-${person.id}` ? (
                                <Check className="w-3 h-3 text-emerald-600" />
                              ) : (
                                <Copy className="w-3 h-3" />
                              )}
                            </button>
                          </div>
                        </div>

                        <span
                          className={`shrink-0 inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                            person.verification_status === 'Pattern Inferred'
                              ? 'bg-amber-50 text-amber-800 border-amber-200'
                              : 'bg-emerald-50 text-emerald-800 border-emerald-200'
                          }`}
                        >
                          <ShieldCheck className="w-3 h-3" />
                          <span>{person.verification_status}</span>
                        </span>
                      </div>

                      <div className="flex items-center gap-3 mt-1.5 text-[11px] text-[#6B6380] flex-wrap">
                        {person.phone && (
                          <span className="inline-flex items-center gap-1">
                            <Phone className="w-3 h-3" />
                            {person.phone}
                          </span>
                        )}
                        {person.linkedin_url && (
                          <a
                            href={person.linkedin_url}
                            target="_blank"
                            rel="noreferrer"
                            onClick={(e) => e.stopPropagation()}
                            className="inline-flex items-center gap-1 text-[#6B46C1] hover:underline"
                          >
                            <Linkedin className="w-3 h-3" />
                            LinkedIn
                          </a>
                        )}
                        {person.source_url && (
                          <a
                            href={person.source_url}
                            target="_blank"
                            rel="noreferrer"
                            onClick={(e) => e.stopPropagation()}
                            className="inline-flex items-center gap-1 hover:underline truncate max-w-[220px]"
                          >
                            <ExternalLink className="w-3 h-3 shrink-0" />
                            <span className="truncate">Source</span>
                          </a>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* AI Cold Email Writer */}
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
                    To: <span className="font-mono text-[#1E182B]">{emailDraft.recipient_email || company.primary_email || 'Select a contact above'}</span>
                  </span>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => handleCopy(`Subject: ${emailDraft.subject}\n\n${emailDraft.body}`, 'full-email')}
                      className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#6B46C1] hover:underline cursor-pointer"
                    >
                      {copiedId === 'full-email' ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                      <span>{copiedId === 'full-email' ? 'Copied' : 'Copy Email'}</span>
                    </button>
                    {/* Open in Mail App button hidden per user request
                    <a
                      href={`mailto:${encodeURIComponent(emailDraft.recipient_email || company.primary_email || '')}?subject=${encodeURIComponent(emailDraft.subject)}&body=${encodeURIComponent(emailDraft.body)}`}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-bold bg-[#1E182B] text-white hover:bg-[#342A4B]"
                    >
                      <Mail className="w-3 h-3" />
                      <span>Open in Mail App</span>
                    </a>
                    */}
                  </div>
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
                Select any contact person above and click <strong>Draft Cold Email</strong> to generate a ready-to-send outreach email tailored to BitVivid&apos;s VMS, AITMS &amp; AI Surveillance offerings.
              </p>
            )}
          </div>

          {/* Delete action */}
          <div className="flex justify-end pt-2">
            <button
              type="button"
              onClick={() => onDeleteCompany(company.id)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold text-rose-700 hover:bg-rose-50 border border-rose-200 cursor-pointer"
            >
              <Trash2 className="w-3.5 h-3.5" />
              <span>Remove Company</span>
            </button>
          </div>
        </div>
      </div>
    </div>,
    document.body
  );
};
