import React, { useState, useEffect, useRef } from 'react';
import Navbar from '../components/Navbar';
import Footer from '../components/Footer';
import { AlertTriangleIcon, FileTextIcon, RotateCcwIcon } from '../components/Icons';
import { apiUrl } from '../api/config';
import { askQuestion } from '../api/ragClient';
import { renderFormattedContent } from '../utils/formatMarkdown';

const DEFAULT_INDEXED_DOCS = [];

const STARTER_PROMPTS = [
  'What key topics and concepts do the documents cover?',
  'Can you summarize the main information in these documents?',
  'What steps, processes, or examples do these documents describe, if any?',
  'What key facts and ideas are supported by the documents?',
];

const RAG_PHASES = [
  'Searching hybrid vector embeddings & BM25 index...',
  'Reranking candidate chunks with Cross-Encoder...',
  'Synthesizing grounded response with LLM...',
];

const FEATURED_EXPLORATIONS = [
  {
    category: 'Topics and concepts',
    prompt: 'What key topics and concepts do the documents cover?',
    tag: 'Topics',
  },
  {
    category: 'Document summary',
    prompt: 'Can you summarize the main information in these documents?',
    tag: 'Summary',
  },
  {
    category: 'Steps and examples',
    prompt: 'What steps, processes, or examples do these documents describe, if any?',
    tag: 'Details',
  },
  {
    category: 'Key information',
    prompt: 'What key facts and ideas are supported by the documents?',
    tag: 'Key points',
  },
];

function isRefusalMessage(message) {
  return message.model === 'abstained-by-gate'
    || /^I could not find enough information\b/i.test(String(message.content || '').trim());
}

const ALLOWED_UPLOAD_EXTENSIONS = new Set([
  '.pdf',
  '.pptx',
  '.ppt',
  '.txt',
  '.md',
  '.docx',
  '.doc',
  '.csv',
]);

function getFileExtension(filename) {
  const name = String(filename || '').trim();
  const dotIdx = name.lastIndexOf('.');
  return dotIdx > 0 ? name.slice(dotIdx).toLowerCase() : '';
}

function getSourceFilename(source) {
  return String(source).split(/[\\/]/).pop() || String(source);
}

export default function TryPage() {
  const [messages, setMessages] = useState([
    {
      role: 'system',
      content:
        "Welcome to **DocSage RAG Studio**.\n\nUpload documents (PDF, PPTX, TXT, DOCX) to the knowledge base on the left to start querying your materials with verified citations.",
      model: 'docsage-engine',
      sources: [],
      contexts: [],
    },
  ]);

  const [inputQuery, setInputQuery] = useState('');
  const [lastQuery, setLastQuery] = useState('');
  const [loading, setLoading] = useState(false);
  const [loadingPhaseIndex, setLoadingPhaseIndex] = useState(0);
  const [error, setError] = useState(null);
  const [copiedIndex, setCopiedIndex] = useState(null);
  const [expandedChunkIndex, setExpandedChunkIndex] = useState(null);
  const [mobileTab, setMobileTab] = useState('chat'); // 'chat' or 'docs'
  const [isDragging, setIsDragging] = useState(false);
  const [indexedDocs, setIndexedDocs] = useState([]);
  const [totalChunks, setTotalChunks] = useState(0);
  const [docsLoaded, setDocsLoaded] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState(null);
  const [deletingDoc, setDeletingDoc] = useState(null);

  const messagesEndRef = useRef(null);
  const inputRef = useRef(null);
  const fileInputRef = useRef(null);
  const abortControllerRef = useRef(null);
  const [resetSuccess, setResetSuccess] = useState(false);

  useEffect(() => {
    document.body.className = 'page-try';
    window.scrollTo(0, 0);

    // Fetch live indexed documents and chunk statistics
    fetch(apiUrl('/api/documents'), { credentials: 'include' })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (data) {
          setIndexedDocs(data.documents || []);
          setTotalChunks(data.total_chunks || 0);
          setDocsLoaded(true);
        }
      })
      .catch((err) => {
        console.info('Using local document cache:', err);
        setIndexedDocs([]);
        setTotalChunks(0);
        setDocsLoaded(false);
      });
  }, []);

  useEffect(() => {
    if (messages.length <= 1 && !loading) return;
    const container = messagesEndRef.current?.parentElement;
    if (container) {
      container.scrollTop = container.scrollHeight;
    }
  }, [messages, loading]);

  // Loading phase ticker
  useEffect(() => {
    let interval;
    if (loading) {
      setLoadingPhaseIndex(0);
      interval = setInterval(() => {
        setLoadingPhaseIndex((prev) => (prev + 1) % RAG_PHASES.length);
      }, 1500);
    }
    return () => clearInterval(interval);
  }, [loading]);

  const handleSend = async (queryText) => {
    const query = (queryText || inputQuery).trim();
    if (!query || loading) return;

    if (docsLoaded && indexedDocs.length === 0 && totalChunks === 0) {
      setInputQuery('');
      setError(null);
      setMessages((prev) => [
        ...prev,
        { role: 'user', content: query },
        {
          role: 'system',
          content:
            'Please upload your documents first before asking questions.\n\nUse **Ingest New File** on the left (`PDF`, `PPTX`, `TXT`, `MD`, `DOCX`, or `CSV`) to upload at least one document, then ask your question.',
          model: 'docsage-engine',
          sources: [],
          contexts: [],
        },
      ]);
      setTimeout(() => inputRef.current?.focus(), 100);
      return;
    }

    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    abortControllerRef.current = new AbortController();

    setLastQuery(query);
    setInputQuery('');
    setError(null);
    setMessages((prev) => [...prev, { role: 'user', content: query }]);
    setLoading(true);

    try {
      // Previous turns let the backend resolve follow-ups ("what about its second unit?").
      const history = messages
        .filter((m) => m.role === 'user' || (
          m.role === 'system'
          && !m.isError
          && m.model !== 'docsage-engine'
          && m.model !== 'error'
          && !isRefusalMessage(m)
        ))
        .slice(-6)
        .map((m) => ({ role: m.role === 'user' ? 'user' : 'assistant', content: String(m.content || '').slice(0, 2000) }));
      const data = await askQuestion(query, abortControllerRef.current.signal, history);
      setMessages((prev) => [
        ...prev,
        {
          role: 'system',
          content: data.answer,
          sources: data.sources || [],
          contexts: data.contexts || [],
          model: data.model || 'rag-pipeline',
          gate: data.gate || null,
          stages: data.pipeline_stages || [],
        },
      ]);
    } catch (err) {
      if (err.name === 'AbortError') {
        return;
      }
      console.error(err);
      const rawMessage = err.message || 'Server error';
      const isNetworkErr =
        err.name === 'TypeError' ||
        /failed to fetch|load failed|networkerror/i.test(rawMessage);
      setError(rawMessage);
      setMessages((prev) => [
        ...prev,
        {
          role: 'system',
          content: isNetworkErr
            ? 'Unable to reach the DocSage backend service. If the server is waking up from sleep or restarting, wait 30 seconds and click **Retry Query**.'
            : `Unable to get answer: **${rawMessage}**.`,
          model: 'error',
          sources: [],
          contexts: [],
          isError: true,
          failedQuery: query,
        },
      ]);
    } finally {
      setLoading(false);
      setTimeout(() => inputRef.current?.focus(), 100);
    }
  };

  const handleCopy = (text, index) => {
    navigator.clipboard?.writeText(text);
    setCopiedIndex(index);
    setTimeout(() => setCopiedIndex(null), 2000);
  };

  const handleClearChat = () => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    setLoading(false);
    setLoadingPhaseIndex(0);
    setInputQuery('');
    setLastQuery('');
    setError(null);
    setExpandedChunkIndex(null);
    setMessages([
      {
        role: 'system',
        content:
            totalChunks > 0
              ? `**Conversation reset.** You can ask any new question across the **${totalChunks} indexed chunks**, or click a starter prompt below.`
              : '**Conversation reset.** Upload a document to start asking questions across your verified materials.',
        model: 'docsage-engine',
        sources: [],
        contexts: [],
      },
    ]);
    setResetSuccess(true);
    setTimeout(() => {
      setResetSuccess(false);
      inputRef.current?.focus();
    }, 2000);
  };

  const handleFileUpload = async (file) => {
    if (!file || uploading) return;

    const ext = getFileExtension(file.name);
    if (!ALLOWED_UPLOAD_EXTENSIONS.has(ext)) {
      const extLabel = ext || 'unknown format';
      const unsupportedMsg = `We don't support this type of document (${extLabel}). Supported formats: PDF, PPTX, PPT, DOCX, DOC, TXT, MD, CSV.`;
      setUploadError(unsupportedMsg);
      setMessages((prev) => [
        ...prev,
        {
          role: 'system',
          content: unsupportedMsg,
          model: 'docsage-engine',
          sources: [],
          contexts: [],
        },
      ]);
      if (fileInputRef.current) {
        fileInputRef.current.value = '';
      }
      return;
    }

    setUploading(true);
    setUploadError(null);

    const formData = new FormData();
    formData.append('file', file);

    try {
      const response = await fetch(apiUrl('/api/upload'), {
        method: 'POST',
        credentials: 'include',
        body: formData,
      });

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({}));
        const serverMsg =
          errorData.error?.message ||
          errorData.detail ||
          `Upload failed with status code ${response.status}`;
        if (response.status === 415) {
          throw new Error(
            serverMsg.toLowerCase().includes("don't support")
              ? serverMsg
              : `We don't support this type of document. ${serverMsg}`
          );
        }
        throw new Error(serverMsg);
      }

      const result = await response.json();

      setIndexedDocs((prev) => [
        {
          name: result.name,
          type: result.type,
          description: result.description,
          meta: result.meta,
        },
        ...prev.filter((d) => d.name !== result.name),
      ]);

      if (result.total_chunks) {
        setTotalChunks(result.total_chunks);
      }
      setDocsLoaded(true);

      setMessages((prev) => [
        ...prev,
        {
          role: 'system',
          content: `Successfully ingested **${result.name}** into the knowledge base (${result.chunks} new chunks generated). Total index size is now **${result.total_chunks} verified chunks**.\n\nYou can now ask questions about this document!`,
          model: 'docsage-engine',
          sources: [result.name],
          contexts: [],
        },
      ]);
    } catch (err) {
      const msg = err?.message || 'Failed to upload document.';
      const isNetworkErr =
        err?.name === 'TypeError' ||
        /failed to fetch|load failed|networkerror/i.test(msg);
      setUploadError(
        isNetworkErr
          ? 'Unable to reach the DocSage backend service. If the server is waking up from sleep or restarting under memory limits, wait 30 seconds and try uploading again.'
          : msg
      );
    } finally {
      setUploading(false);
      if (fileInputRef.current) {
        fileInputRef.current.value = '';
      }
    }
  };

  const handleFileInputChange = (e) => {
    const file = e.target.files?.[0];
    if (file) {
      handleFileUpload(file);
    }
  };

  const handleDragOver = (e) => {
    e.preventDefault();
    setIsDragging(true);
  };

  const handleDragLeave = (e) => {
    e.preventDefault();
    setIsDragging(false);
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setIsDragging(false);
    const file = e.dataTransfer?.files?.[0];
    if (file) {
      handleFileUpload(file);
    }
  };

  const handleUploadBoxClick = () => {
    if (!uploading) {
      fileInputRef.current?.click();
    }
  };

  const handleDeleteDoc = async (docName, e) => {
    e.stopPropagation();
    if (
      !window.confirm(
        `Are you sure you want to remove "${docName}" from the knowledge base?\n\nThis will permanently remove its vector embeddings and search index.`
      )
    ) {
      return;
    }

    setDeletingDoc(docName);
    try {
      const response = await fetch(apiUrl(`/api/documents/${encodeURIComponent(docName)}`), {
        method: 'DELETE',
        credentials: 'include',
      });

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({}));
        throw new Error(
          errorData.error?.message || errorData.detail || `Deletion failed with status code ${response.status}`
        );
      }

      const result = await response.json();

      setIndexedDocs((prev) => prev.filter((d) => d.name !== docName));
      if (result.total_chunks !== undefined) {
        setTotalChunks(result.total_chunks);
      }

      setMessages((prev) => [
        ...prev,
        {
          role: 'system',
          content: `Successfully removed **${docName}** from the knowledge base (${result.deleted_chunks || 0} chunks removed). Active index now has **${result.total_chunks} verified chunks**.`,
          model: 'docsage-engine',
          sources: [],
          contexts: [],
        },
      ]);
    } catch (err) {
      alert(`Failed to remove document: ${err.message}`);
    } finally {
      setDeletingDoc(null);
    }
  };

  return (
    <>
      <Navbar />

      <main id="main-content" className="try-layout" role="main">
        <h1 className="sr-only">DocSage RAG Studio</h1>
        {/* Mobile View Switcher */}
        <div className="mobile-view-tabs" role="tablist" aria-label="View Switcher">
          <button
            type="button"
            role="tab"
            aria-selected={mobileTab === 'chat'}
            className={`tab-btn ${mobileTab === 'chat' ? 'active' : ''}`}
            onClick={() => setMobileTab('chat')}
          >
            Query Engine
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mobileTab === 'docs'}
            className={`tab-btn ${mobileTab === 'docs' ? 'active' : ''}`}
            onClick={() => setMobileTab('docs')}
          >
            Knowledge Base ({indexedDocs.length})
          </button>
        </div>

        <div className="try-container">
          {/* Left Sidebar: Knowledge Base */}
          <aside className={`try-sidebar ${mobileTab === 'docs' ? 'mobile-visible' : ''}`} aria-label="Knowledge Base">
            <div className="try-sidebar__header">
              <div className="sidebar-title-row">
                <h2>Knowledge Base</h2>
                <span className="doc-count-badge">{totalChunks} Chunks</span>
              </div>
              <p>Hybrid vector + BM25 indexed sources</p>
            </div>

            {/* Document List */}
            <div className="doc-list">
              <div className="doc-list__title">INDEXED REPOSITORIES</div>

              {indexedDocs.length === 0 ? (
                <div className="doc-empty-state">
                  <p className="doc-empty-state__title">No documents indexed yet</p>
                  <p className="doc-empty-state__desc">Upload a document below to populate your knowledge base.</p>
                </div>
              ) : (
                <div className="doc-list__items" role="list" aria-label="Indexed repositories">
                  {indexedDocs.map((doc, idx) => (
                  <div key={idx} className="doc-item" role="listitem">
                  <div className={`doc-icon-wrap ${doc.type}`}>
                    {doc.type === 'pdf' ? (
                      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>
                        <polyline points="14 2 14 8 20 8"></polyline>
                        <line x1="16" y1="13" x2="8" y2="13"></line>
                        <line x1="16" y1="17" x2="8" y2="17"></line>
                        <polyline points="10 9 9 9 8 9"></polyline>
                      </svg>
                    ) : (
                      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                        <rect x="2" y="3" width="20" height="14" rx="2" ry="2"></rect>
                        <line x1="8" y1="21" x2="16" y2="21"></line>
                        <line x1="12" y1="17" x2="12" y2="21"></line>
                      </svg>
                    )}
                  </div>
                  <div className="doc-info">
                    <span className="doc-name" title={doc.name}>{doc.name}</span>
                    <span className="doc-desc">{doc.description}</span>
                    <span className="doc-meta">{doc.meta}</span>
                  </div>
                  <button
                    type="button"
                    className="doc-delete-btn"
                    onClick={(e) => handleDeleteDoc(doc.name, e)}
                    disabled={deletingDoc === doc.name}
                    title={`Remove ${doc.name} from knowledge base`}
                    aria-label={`Remove ${doc.name} from knowledge base`}
                  >
                    {deletingDoc === doc.name ? (
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ animation: 'spin 1s linear infinite' }} aria-hidden="true">
                        <line x1="12" y1="2" x2="12" y2="6"></line>
                        <line x1="12" y1="18" x2="12" y2="22"></line>
                        <line x1="4.93" y1="4.93" x2="7.76" y2="7.76"></line>
                        <line x1="16.24" y1="16.24" x2="19.07" y2="19.07"></line>
                      </svg>
                    ) : (
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                        <polyline points="3 6 5 6 21 6"></polyline>
                        <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path>
                        <line x1="10" y1="11" x2="10" y2="17"></line>
                        <line x1="14" y1="11" x2="14" y2="17"></line>
                      </svg>
                    )}
                  </button>
                  </div>
                  ))}
                </div>
              )}
            </div>

            {/* Upload Zone with Drag & Drop */}
            <input
              type="file"
              ref={fileInputRef}
              onChange={handleFileInputChange}
              accept=".pdf,.pptx,.ppt,.txt,.md,.docx,.doc,.csv"
              style={{ display: 'none' }}
              aria-hidden="true"
            />
            <div
              className={`upload-box ${isDragging ? 'is-dragging' : ''} ${uploading ? 'is-uploading' : ''}`}
              tabIndex="0"
              role="button"
              aria-label="Upload document area"
              onClick={handleUploadBoxClick}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  handleUploadBoxClick();
                }
              }}
              onDragOver={handleDragOver}
              onDragLeave={handleDragLeave}
              onDrop={handleDrop}
            >
              <div className="upload-icon-circle">
                {uploading ? (
                  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ animation: 'spin 1s linear infinite' }} aria-hidden="true">
                    <line x1="12" y1="2" x2="12" y2="6"></line>
                    <line x1="12" y1="18" x2="12" y2="22"></line>
                    <line x1="4.93" y1="4.93" x2="7.76" y2="7.76"></line>
                    <line x1="16.24" y1="16.24" x2="19.07" y2="19.07"></line>
                    <line x1="2" y1="12" x2="6" y2="12"></line>
                    <line x1="18" y1="12" x2="22" y2="12"></line>
                    <line x1="4.93" y1="19.07" x2="7.76" y2="16.24"></line>
                    <line x1="16.24" y1="7.76" x2="19.07" y2="4.93"></line>
                  </svg>
                ) : (
                  <svg
                    width="20"
                    height="20"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden="true"
                  >
                    <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path>
                    <polyline points="17 8 12 3 7 8"></polyline>
                    <line x1="12" y1="3" x2="12" y2="15"></line>
                  </svg>
                )}
              </div>
              <p className="upload-title">
                {uploading
                  ? 'Ingesting & Indexing...'
                  : isDragging
                  ? 'Drop File to Ingest'
                  : 'Ingest New File'}
              </p>
              <p className="upload-subtitle">
                {uploading ? 'Processing vector embeddings' : 'PDF, PPTX, DOCX, TXT, MD, CSV'}
              </p>
            </div>
            {uploadError && (
              <div className="upload-error-banner" role="alert">
                <AlertTriangleIcon size={15} />
                <span>{uploadError}</span>
              </div>
            )}
          </aside>

          {/* Right Main Area: Chat & Retrieval */}
          <section className={`try-chat ${mobileTab === 'chat' ? 'mobile-visible' : ''}`} aria-label="RAG Query Engine">
            <header className="chat-header">
              <div className="chat-header__title">
                <h2>Query Engine</h2>
                <span className="status-badge" aria-live="polite">
                  <span className="dot" aria-hidden="true"></span>
                  {loading ? 'Processing Pipeline' : 'System Ready'}
                </span>
              </div>
              <div className="chat-header__actions">
                <button
                  type="button"
                  className={`btn-clear-chat ${resetSuccess ? 'is-success' : ''}`}
                  onClick={handleClearChat}
                  title="Reset conversation and query engine (clears chat messages and cancels active queries)"
                  aria-label="Reset conversation history and query engine"
                >
                  {resetSuccess ? (
                    <>
                      <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                        <polyline points="20 6 9 17 4 12"></polyline>
                      </svg>
                      <span>Reset!</span>
                    </>
                  ) : (
                    <>
                      <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                        <polyline points="3 6 5 6 21 6"></polyline>
                        <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path>
                      </svg>
                      <span>Reset</span>
                    </>
                  )}
                </button>
              </div>
            </header>

            {/* Starter Prompts Bar */}
            <div className="starter-prompts-bar" aria-label="Suggested starter queries">
              <span className="starter-label">Suggestions:</span>
              <div className="starter-pills-list">
                {STARTER_PROMPTS.map((prompt, idx) => (
                  <button
                    key={idx}
                    type="button"
                    className="starter-pill"
                    onClick={() => handleSend(prompt)}
                    disabled={loading}
                    aria-label={`Ask: ${prompt}`}
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>

            {/* Messages Feed */}
            <div className="chat-messages" role="log" aria-live="polite">
              {messages.length === 1 && messages[0].role === 'system' && (
                <div className="empty-chat-hero">
                  <h3 className="empty-chat-title">Explore Grounded Knowledge</h3>
                  <p className="empty-chat-desc">
                    {totalChunks > 0
                      ? `DocSage queries ${totalChunks} verified chunks using dense vector embeddings and lexical BM25 matching.`
                      : 'Upload a document (PDF, PPTX, TXT, DOCX) to the knowledge base on the left to start querying.'}
                  </p>
                  {totalChunks > 0 && (
                    <div className="empty-cards-grid">
                      {FEATURED_EXPLORATIONS.map((item, fIdx) => (
                        <button
                          key={fIdx}
                          type="button"
                          className="empty-prompt-card"
                          onClick={() => handleSend(item.prompt)}
                          disabled={loading}
                        >
                          <span className="empty-prompt-tag">{item.tag}</span>
                          <span className="empty-prompt-text">{item.prompt}</span>
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {messages.map((msg, index) => (
                <div key={index} className={`message ${msg.role}`}>
                  {msg.role === 'system' && (
                    <div className="avatar" aria-hidden="true">
                      M
                    </div>
                  )}

                  <div className="msg-content">
                    {msg.isError ? (
                      <div className="chat-error-card" role="alert">
                        <div className="chat-error-header">
                          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                            <circle cx="12" cy="12" r="10"></circle>
                            <line x1="12" y1="8" x2="12" y2="12"></line>
                            <line x1="12" y1="16" x2="12.01" y2="16"></line>
                          </svg>
                          <span>Query Execution Failed</span>
                        </div>
                        <p className="chat-error-msg">
                          {msg.content.replace(/\*\*/g, '')}
                        </p>
                        <div className="chat-error-actions">
                          {msg.failedQuery && (
                            <button
                              type="button"
                              className="btn-retry-query"
                              onClick={() => handleSend(msg.failedQuery)}
                              disabled={loading}
                            >
                              <RotateCcwIcon size={14} />
                              <span>Retry Query</span>
                            </button>
                          )}
                        </div>
                      </div>
                    ) : (
                      <>
                        <div className="msg-header-row">
                          {msg.role === 'system' && msg.model && msg.model !== 'docsage-engine' && (
                            <span className="model-badge">
                              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                                <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"></polygon>
                              </svg>
                              {msg.model}
                            </span>
                          )}
                          {msg.role === 'system' && (
                            <button
                              type="button"
                              className="btn-copy-msg"
                              onClick={() => handleCopy(msg.content, index)}
                              title="Copy response"
                              aria-label={copiedIndex === index ? 'Copied to clipboard' : 'Copy response text'}
                            >
                              {copiedIndex === index ? (
                                <>
                                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                                    <polyline points="20 6 9 17 4 12"></polyline>
                                  </svg>
                                  <span className="copy-label">Copied!</span>
                                </>
                              ) : (
                                <>
                                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                                    <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                                    <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                                  </svg>
                                  <span className="copy-label">Copy</span>
                                </>
                              )}
                            </button>
                          )}
                        </div>

                        <div className="msg-text-body">
                          {renderFormattedContent(msg.content)}
                        </div>

                        {/* Citations & Evidence Grounding */}
                        {((msg.sources && msg.sources.length > 0) || (msg.contexts && msg.contexts.length > 0)) && (
                          <div className="citations-container">
                            {msg.sources && msg.sources.length > 0 && (
                              <div className="citations-header">
                                <span className="citations-label">Sources:</span>
                                {[...new Set(msg.sources)].slice(0, 3).map((src) => (
                                  <span key={src} className="citation-pill" title={src}>
                                    <FileTextIcon size={13} />
                                    <span>{getSourceFilename(src)}</span>
                                  </span>
                                ))}
                              </div>
                            )}

                            {/* Expandable Ground-Truth Chunks */}
                            {msg.contexts && msg.contexts.length > 0 && (
                              <div className="chunks-inspector">
                                <button
                                  type="button"
                                  className="btn-inspect-chunks"
                                  onClick={() => setExpandedChunkIndex(expandedChunkIndex === index ? null : index)}
                                  aria-expanded={expandedChunkIndex === index}
                                  aria-label="Inspect retrieved document chunks"
                                >
                                  <svg
                                    width="14"
                                    height="14"
                                    viewBox="0 0 24 24"
                                    fill="none"
                                    stroke="currentColor"
                                    strokeWidth="2"
                                    className={`btn-inspect-chunks__chevron ${expandedChunkIndex === index ? 'is-expanded' : ''}`}
                                    aria-hidden="true"
                                  >
                                    <polyline points="6 9 12 15 18 9"></polyline>
                                  </svg>
                                  <span>
                                    {expandedChunkIndex === index ? 'Hide' : 'Inspect'} Retrieved Ground Truth ({msg.contexts.length} chunks)
                                  </span>
                                </button>

                                {expandedChunkIndex === index && (
                                  <div className="chunks-list" role="region" aria-label="Retrieved Chunks Detail">
                                    {msg.contexts.map((chunk, cIdx) => (
                                      <div key={cIdx} className="chunk-card">
                                        <div className="chunk-card__header">
                                          <span className="chunk-rank">Rank #{cIdx + 1}</span>
                                          <span className="chunk-source">
                                            {msg.sources?.[cIdx] ? getSourceFilename(msg.sources[cIdx]) : 'Source not provided'}
                                          </span>
                                        </div>
                                        <pre className="chunk-text">{chunk}</pre>
                                      </div>
                                    ))}
                                  </div>
                                )}
                              </div>
                            )}
                          </div>
                        )}

                        {msg.role === 'system'
                          && msg.model !== 'docsage-engine'
                          && !msg.isError
                          && !msg.sources?.length
                          && !msg.contexts?.length && (
                            <p className="retrieval-empty-note" role="status">
                              No source passages were returned
                              {msg.gate?.decision ? ` (search status: ${msg.gate.decision})` : ''}.
                              Check that the document is indexed, then try a specific topic or section.
                            </p>
                          )}
                      </>
                    )}
                  </div>
                </div>
              ))}

              {/* Multi-Stage Loading Feedback */}
              {loading && (
                <div className="message system loading-state" aria-live="assertive">
                  <div className="avatar pulsing" aria-hidden="true">
                    M
                  </div>
                  <div className="msg-content loading-content">
                    <div className="loading-spinner-row">
                      <div className="loading-dots" aria-hidden="true">
                        <span></span>
                        <span></span>
                        <span></span>
                      </div>
                      <span className="loading-phase-text">{RAG_PHASES[loadingPhaseIndex]}</span>
                    </div>
                  </div>
                </div>
              )}
              <div ref={messagesEndRef} />
            </div>

            {/* Input & Controls */}
            <div className="chat-input-wrapper">
              <form className="chat-input-box" onSubmit={(e) => { e.preventDefault(); handleSend(); }}>
                <label htmlFor="rag-query-input" className="sr-only">
                  Ask a question across your documents
                </label>
                <input
                  id="rag-query-input"
                  ref={inputRef}
                  type="text"
                  className="chat-input"
                  placeholder="Ask any question across your documents..."
                  value={inputQuery}
                  onChange={(e) => setInputQuery(e.target.value)}
                  disabled={loading}
                  autoComplete="off"
                />
                <button
                  type="submit"
                  className="chat-send"
                  disabled={loading || !inputQuery.trim()}
                  aria-label="Send query"
                  title="Send query"
                >
                  <svg
                    width="18"
                    height="18"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2.2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden="true"
                  >
                    <line x1="22" y1="2" x2="11" y2="13"></line>
                    <polygon points="22 2 15 22 11 13 2 9 22 2"></polygon>
                  </svg>
                </button>
              </form>

              <div className="chat-footer-text">
                <span>Deterministic Grounding</span> • <span>Vector + BM25 Hybrid</span> • <span>Cross-Encoder Verified</span>
              </div>
            </div>
          </section>
        </div>
      </main>

      <Footer />
    </>
  );
}
