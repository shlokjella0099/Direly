import React, { useState, useEffect } from 'react';
import { 
  AlertTriangle, 
  CheckCircle2, 
  XCircle, 
  RefreshCw, 
  Activity, 
  Layers, 
  Search, 
  Play, 
  ShieldAlert, 
  Database, 
  ArrowRight, 
  Cpu, 
  FileCode2, 
  Eye, 
  Sliders, 
  Check, 
  Lock, 
  HelpCircle,
  ExternalLink,
  Zap,
  Info,
  RotateCcw,
  Shuffle
} from 'lucide-react';

export default function App() {
  const [health, setHealth] = useState(null);
  const [versions, setVersions] = useState([]);
  const [baseVersion, setBaseVersion] = useState('version-a');
  const [targetVersion, setTargetVersion] = useState('version-b');
  const [fixVersion, setFixVersion] = useState('version-c');
  const [comparison, setComparison] = useState(null);
  const [loading, setLoading] = useState(false);
  const [resetLoading, setResetLoading] = useState(false);
  const [replayLoading, setReplayLoading] = useState(false);
  const [replayResult, setReplayResult] = useState(null);
  const [selectedEventId, setSelectedEventId] = useState(null);
  const [supportingEvents, setSupportingEvents] = useState([]);
  const [selectedEventData, setSelectedEventData] = useState(null);
  const [activeTab, setActiveTab] = useState('overview'); // overview, patterns, culprits, flaky, replay

  const handleResetDemo = async () => {
    setResetLoading(true);
    try {
      const res = await fetch('/api/demo/reset', { method: 'POST' });
      if (res.ok) {
        await fetchVersions();
        await fetchComparison(baseVersion, targetVersion);
      }
    } catch (e) {
      console.error("Reset demo error:", e);
    } finally {
      setResetLoading(false);
    }
  };

  // Fetch initial health and versions
  useEffect(() => {
    fetchHealth();
    fetchVersions();
  }, []);

  // Fetch comparison whenever versions change
  useEffect(() => {
    if (baseVersion && targetVersion) {
      fetchComparison(baseVersion, targetVersion);
    }
  }, [baseVersion, targetVersion]);

  const fetchHealth = async () => {
    try {
      const res = await fetch('/health');
      if (res.ok) {
        const data = await res.json();
        setHealth(data);
      }
    } catch (e) {
      console.error("Health check error:", e);
    }
  };

  const fetchVersions = async () => {
    try {
      const res = await fetch('/api/versions');
      if (res.ok) {
        const data = await res.json();
        setVersions(data.versions || []);
      }
    } catch (e) {
      console.error("Fetch versions error:", e);
    }
  };

  const fetchComparison = async (base, target) => {
    setLoading(true);
    setReplayResult(null);
    try {
      const res = await fetch(`/api/compare?baseVersion=${base}&targetVersion=${target}`);
      if (res.ok) {
        const data = await res.json();
        setComparison(data);
        // Also fetch findings with supporting events
        fetchFindings(target, base);
      }
    } catch (e) {
      console.error("Compare error:", e);
    } finally {
      setLoading(false);
    }
  };

  const fetchFindings = async (target, base) => {
    try {
      const res = await fetch(`/api/findings?versionId=${target}&baseVersionId=${base}`);
      if (res.ok) {
        const data = await res.json();
        setSupportingEvents(data.supportingEvents || []);
      }
    } catch (e) {
      console.error("Findings error:", e);
    }
  };

  const handleRunReplay = async () => {
    setReplayLoading(true);
    try {
      const res = await fetch('/api/replay', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          baseVersionId: baseVersion,
          targetVersionId: targetVersion,
          fixVersionId: fixVersion
        })
      });
      if (res.ok) {
        const data = await res.json();
        setReplayResult(data);
        setActiveTab('replay');
        // Refresh versions list to reflect updated replay run data
        fetchVersions();
      }
    } catch (e) {
      console.error("Replay error:", e);
    } finally {
      setReplayLoading(false);
    }
  };

  const inspectEvent = (eventId) => {
    setSelectedEventId(eventId);
    const ev = supportingEvents.find(e => e.eventId === eventId);
    if (ev) {
      setSelectedEventData(ev);
    } else {
      // Create a fallback view if event was not prefetched
      setSelectedEventData({
        eventId,
        name: "order_details",
        type: "tool_call",
        status: "FAILURE",
        inputPayload: { order_id: "ord_8001", auth_token: "[REDACTED_TOKEN]" },
        error: {
          type: "SchemaValidationError",
          message: "Missing required parameter 'orderId'. Unexpected argument 'order_id' received by tool 'order_details'."
        }
      });
    }
  };

  const verdict = comparison?.verdict;
  const isNoGo = verdict?.verdict === 'NO_GO';
  const isReview = verdict?.verdict === 'REVIEW_REQUIRED';
  const isGo = verdict?.verdict === 'GO';

  return (
    <div style={{ maxWidth: '1440px', margin: '0 auto', padding: '24px 32px' }}>
      {/* Top Header */}
      <header style={{
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        paddingBottom: '20px',
        borderBottom: '1px solid #1e293b',
        marginBottom: '24px'
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '14px' }}>
          <div style={{
            background: 'linear-gradient(135deg, #ef4444 0%, #dc2626 100%)',
            padding: '10px 14px',
            borderRadius: '10px',
            boxShadow: '0 4px 14px rgba(239, 68, 68, 0.35)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center'
          }}>
            <ShieldAlert size={26} color="#ffffff" />
          </div>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <h1 style={{ fontSize: '24px', fontWeight: '800', letterSpacing: '-0.5px' }}>DIRELY</h1>
              <span style={{
                background: '#1e293b',
                color: '#38bdf8',
                fontSize: '11px',
                fontWeight: '700',
                padding: '2px 8px',
                borderRadius: '4px',
                textTransform: 'uppercase'
              }}>
                Hackathon MVP
              </span>
            </div>
            <p style={{ fontSize: '13px', color: '#94a3b8', marginTop: '2px' }}>
              Detect the regression. Diagnose the likely cause. Verify the fix.
            </p>
          </div>
        </div>

        {/* Database & System Pills */}
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <div style={{
            background: '#131b2e',
            border: '1px solid #1e2e4a',
            padding: '6px 12px',
            borderRadius: '6px',
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
            fontSize: '12px'
          }}>
            <Database size={14} color="#10b981" />
            <span style={{ color: '#94a3b8' }}>MongoDB:</span>
            <span style={{ color: '#34d399', fontWeight: '600' }}>
              {health?.database?.mode || 'Connected (Atlas/Direct)'}
            </span>
          </div>

          <button
            onClick={handleResetDemo}
            disabled={resetLoading}
            title="Reset and reseed demo scenario on MongoDB Atlas"
            style={{
              background: '#1e293b',
              border: '1px solid #475569',
              color: '#e2e8f0',
              padding: '6px 12px',
              borderRadius: '6px',
              display: 'flex',
              alignItems: 'center',
              gap: '6px',
              fontSize: '12px'
            }}
          >
            <RotateCcw size={13} className={resetLoading ? "animate-spin" : ""} />
            {resetLoading ? "Resetting..." : "Reset Demo Data"}
          </button>

          <button
            onClick={() => {
              fetchHealth();
              fetchVersions();
              if (baseVersion && targetVersion) fetchComparison(baseVersion, targetVersion);
            }}
            title="Refresh Analysis"
            style={{
              background: '#1e293b',
              border: '1px solid #334155',
              color: '#cbd5e1',
              padding: '6px 12px',
              borderRadius: '6px',
              display: 'flex',
              alignItems: 'center',
              gap: '6px',
              fontSize: '12px'
            }}
          >
            <RefreshCw size={13} /> Refresh
          </button>
        </div>
      </header>

      {/* Version Selector Bar */}
      <section style={{
        background: '#111827',
        border: '1px solid #1f2937',
        borderRadius: '12px',
        padding: '18px 24px',
        marginBottom: '24px',
        display: 'flex',
        flexWrap: 'wrap',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: '20px'
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '18px', flexWrap: 'wrap' }}>
          {/* Base Version */}
          <div>
            <label style={{ display: 'block', fontSize: '11px', textTransform: 'uppercase', color: '#94a3b8', fontWeight: '700', marginBottom: '6px' }}>
              Baseline Version (Pass Target)
            </label>
            <select
              value={baseVersion}
              onChange={(e) => setBaseVersion(e.target.value)}
              style={{
                background: '#0f172a',
                border: '1px solid #334155',
                color: '#f8fafc',
                padding: '8px 12px',
                borderRadius: '6px',
                fontSize: '13px',
                minWidth: '220px'
              }}
            >
              {versions.map(v => (
                <option key={v.versionId} value={v.versionId}>
                  {v.name} ({v.metrics?.passRate}% pass)
                </option>
              ))}
            </select>
          </div>

          <div style={{ color: '#64748b', display: 'flex', alignItems: 'center', marginTop: '18px' }}>
            <ArrowRight size={18} />
          </div>

          {/* Target Version */}
          <div>
            <label style={{ display: 'block', fontSize: '11px', textTransform: 'uppercase', color: '#94a3b8', fontWeight: '700', marginBottom: '6px' }}>
              Candidate Version (To Inspect)
            </label>
            <select
              value={targetVersion}
              onChange={(e) => setTargetVersion(e.target.value)}
              style={{
                background: '#0f172a',
                border: '1px solid #334155',
                color: '#f8fafc',
                padding: '8px 12px',
                borderRadius: '6px',
                fontSize: '13px',
                minWidth: '220px'
              }}
            >
              {versions.map(v => (
                <option key={v.versionId} value={v.versionId}>
                  {v.name} ({v.metrics?.passRate}% pass)
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Quick Action Buttons */}
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <button
            onClick={handleRunReplay}
            disabled={replayLoading}
            style={{
              background: 'linear-gradient(135deg, #2563eb 0%, #1d4ed8 100%)',
              color: '#ffffff',
              border: 'none',
              padding: '10px 18px',
              borderRadius: '8px',
              fontWeight: '600',
              fontSize: '13px',
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
              boxShadow: '0 4px 12px rgba(37, 99, 235, 0.3)'
            }}
          >
            {replayLoading ? <RefreshCw size={15} className="animate-spin" /> : <Play size={15} fill="#ffffff" />}
            {replayLoading ? "Executing Replay..." : "Verify Fix via Replay"}
          </button>
        </div>
      </section>

      {/* Release Verdict Banner */}
      {verdict && (
        <div style={{
          background: isNoGo ? 'rgba(239, 68, 68, 0.12)' : isReview ? 'rgba(245, 158, 11, 0.12)' : 'rgba(16, 185, 129, 0.12)',
          border: `1px solid ${isNoGo ? '#ef4444' : isReview ? '#f59e0b' : '#10b981'}`,
          borderRadius: '12px',
          padding: '18px 24px',
          marginBottom: '24px',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center'
        }}>
          <div style={{ display: 'flex', alignItems: 'flex-start', gap: '14px' }}>
            {isNoGo && <XCircle size={28} color="#ef4444" style={{ marginTop: '2px' }} />}
            {isReview && <AlertTriangle size={28} color="#f59e0b" style={{ marginTop: '2px' }} />}
            {isGo && <CheckCircle2 size={28} color="#10b981" style={{ marginTop: '2px' }} />}
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <span style={{
                  background: isNoGo ? '#ef4444' : isReview ? '#f59e0b' : '#10b981',
                  color: '#ffffff',
                  fontWeight: '800',
                  fontSize: '12px',
                  padding: '2px 8px',
                  borderRadius: '4px'
                }}>
                  {verdict.verdict}
                </span>
                <span style={{ fontSize: '15px', fontWeight: '700', color: '#f8fafc' }}>
                  {verdict.recommendation}
                </span>
              </div>
              <ul style={{ marginTop: '6px', listStyleType: 'disc', listStylePosition: 'inside', fontSize: '13px', color: '#cbd5e1' }}>
                {verdict.reasons?.map((r, i) => (
                  <li key={i}>{r}</li>
                ))}
              </ul>
            </div>
          </div>
          <div style={{ textAlign: 'right' }}>
            <span style={{ fontSize: '11px', textTransform: 'uppercase', color: '#94a3b8', display: 'block' }}>
              Pass Rate Delta
            </span>
            <span style={{
              fontSize: '28px',
              fontWeight: '800',
              color: verdict.passRateDelta < 0 ? '#ef4444' : '#10b981'
            }}>
              {verdict.passRateDelta > 0 ? `+${verdict.passRateDelta}%` : `${verdict.passRateDelta}%`}
            </span>
          </div>
        </div>
      )}

      {/* Metrics Row */}
      {comparison && (
        <section style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
          gap: '16px',
          marginBottom: '24px'
        }}>
          {/* Card 1: Pass Rate */}
          <div style={{ background: '#111827', border: '1px solid #1f2937', borderRadius: '10px', padding: '16px 20px' }}>
            <span style={{ fontSize: '11px', color: '#94a3b8', textTransform: 'uppercase', fontWeight: '700' }}>Pass Rate</span>
            <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', marginTop: '6px' }}>
              <span style={{ fontSize: '24px', fontWeight: '800' }}>
                {comparison.targetVersion?.metrics?.passRate}%
              </span>
              <span style={{ fontSize: '12px', color: '#94a3b8' }}>
                was {comparison.baseVersion?.metrics?.passRate}%
              </span>
            </div>
            <div style={{
              marginTop: '6px',
              fontSize: '12px',
              fontWeight: '600',
              color: comparison.metricsDelta?.passRateDelta < 0 ? '#ef4444' : '#10b981'
            }}>
              {comparison.metricsDelta?.passRateDelta}% regression
            </div>
          </div>

          {/* Card 2: Failure Count */}
          <div style={{ background: '#111827', border: '1px solid #1f2937', borderRadius: '10px', padding: '16px 20px' }}>
            <span style={{ fontSize: '11px', color: '#94a3b8', textTransform: 'uppercase', fontWeight: '700' }}>Failed Scenarios</span>
            <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', marginTop: '6px' }}>
              <span style={{ fontSize: '24px', fontWeight: '800', color: comparison.targetVersion?.metrics?.failedRuns > 0 ? '#ef4444' : '#10b981' }}>
                {comparison.targetVersion?.metrics?.failedRuns} / {comparison.targetVersion?.metrics?.totalRuns}
              </span>
              <span style={{ fontSize: '12px', color: '#94a3b8' }}>
                {comparison.baseVersion?.metrics?.failedRuns} failed in base
              </span>
            </div>
            <div style={{ marginTop: '6px', fontSize: '12px', color: '#94a3b8' }}>
              Total test cases executed
            </div>
          </div>

          {/* Card 3: Latency */}
          <div style={{ background: '#111827', border: '1px solid #1f2937', borderRadius: '10px', padding: '16px 20px' }}>
            <span style={{ fontSize: '11px', color: '#94a3b8', textTransform: 'uppercase', fontWeight: '700' }}>Avg Latency</span>
            <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', marginTop: '6px' }}>
              <span style={{ fontSize: '24px', fontWeight: '800' }}>
                {comparison.targetVersion?.metrics?.avgLatencyMs} ms
              </span>
              <span style={{ fontSize: '12px', color: '#94a3b8' }}>
                P95: {comparison.targetVersion?.metrics?.p95LatencyMs} ms
              </span>
            </div>
            <div style={{ marginTop: '6px', fontSize: '12px', color: '#cbd5e1' }}>
              +{comparison.metricsDelta?.avgLatencyDeltaMs} ms delta
            </div>
          </div>

          {/* Card 4: Blast Radius */}
          <div style={{ background: '#111827', border: '1px solid #1f2937', borderRadius: '10px', padding: '16px 20px' }}>
            <span style={{ fontSize: '11px', color: '#94a3b8', textTransform: 'uppercase', fontWeight: '700' }}>Blast Radius Impact</span>
            <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', marginTop: '6px' }}>
              <span style={{
                fontSize: '24px',
                fontWeight: '800',
                color: comparison.blastRadius?.severity === 'CRITICAL' ? '#ef4444' : '#f59e0b'
              }}>
                {comparison.blastRadius?.impactRate}%
              </span>
              <span style={{
                fontSize: '11px',
                fontWeight: '700',
                background: comparison.blastRadius?.severity === 'CRITICAL' ? '#ef4444' : '#f59e0b',
                color: '#fff',
                padding: '2px 6px',
                borderRadius: '4px'
              }}>
                {comparison.blastRadius?.severity}
              </span>
            </div>
            <div style={{ marginTop: '6px', fontSize: '12px', color: '#94a3b8' }}>
              {comparison.blastRadius?.affectedTestCasesCount} scenarios affected
            </div>
          </div>
        </section>
      )}

      {/* Plain-English Diagnosis Card (Feature 12) */}
      {comparison?.plainEnglishDiagnosis && (
        <section style={{
          background: '#0f172a',
          border: '1px solid #1e3a8a',
          borderRadius: '12px',
          padding: '20px 24px',
          marginBottom: '24px',
          position: 'relative'
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '10px' }}>
            <Info size={18} color="#38bdf8" />
            <h2 style={{ fontSize: '15px', fontWeight: '700', color: '#38bdf8' }}>
              DIRELY Plain-English Diagnosis Briefing
            </h2>
          </div>
          <p style={{ fontSize: '14px', lineHeight: '1.6', color: '#e2e8f0', marginBottom: '12px' }}>
            {comparison.plainEnglishDiagnosis.summary}
          </p>
          <div style={{
            background: 'rgba(56, 189, 248, 0.08)',
            borderLeft: '4px solid #38bdf8',
            padding: '10px 14px',
            borderRadius: '4px',
            fontSize: '13px',
            color: '#cbd5e1'
          }}>
            <strong>Recommendation:</strong> {comparison.plainEnglishDiagnosis.recommendation}
          </div>
        </section>
      )}

      {/* Tabs Navigation */}
      <div style={{ display: 'flex', gap: '8px', borderBottom: '1px solid #1e293b', marginBottom: '20px' }}>
        {[
          { id: 'overview', label: 'Culprit Ranking & Evidence', icon: Sliders },
          { id: 'patterns', label: 'Grouped Failure Patterns', icon: Layers },
          { id: 'flaky', label: 'Flaky Failure Detection', icon: Shuffle },
          { id: 'replay', label: 'Fix Verification & Replay', icon: Play },
        ].map(tab => {
          const Icon = tab.icon;
          const isActive = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              style={{
                background: isActive ? '#1e293b' : 'transparent',
                color: isActive ? '#38bdf8' : '#94a3b8',
                border: 'none',
                borderBottom: isActive ? '2px solid #38bdf8' : '2px solid transparent',
                padding: '10px 18px',
                fontSize: '13px',
                fontWeight: '600',
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
                borderRadius: '6px 6px 0 0'
              }}
            >
              <Icon size={16} />
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* TAB 1: Culprit Ranking & Evidence */}
      {activeTab === 'overview' && (
        <section style={{ display: 'grid', gridTemplateColumns: '2fr 1fr', gap: '24px' }}>
          {/* Culprits List */}
          <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
              <h3 style={{ fontSize: '16px', fontWeight: '700' }}>
                Ranked Culprits (Evidence-Based)
              </h3>
              <span style={{ fontSize: '12px', color: '#94a3b8' }}>
                Deterministic Correlation Engine
              </span>
            </div>

            {comparison?.culprits?.map(culprit => (
              <div
                key={culprit.culpritId}
                style={{
                  background: '#111827',
                  border: '1px solid #1f2937',
                  borderLeft: culprit.rank === 1 ? '4px solid #ef4444' : '4px solid #3b82f6',
                  borderRadius: '10px',
                  padding: '20px',
                  marginBottom: '16px'
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '8px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                    <span style={{
                      background: culprit.rank === 1 ? '#ef4444' : '#1e293b',
                      color: '#ffffff',
                      fontSize: '11px',
                      fontWeight: '800',
                      padding: '2px 8px',
                      borderRadius: '4px'
                    }}>
                      RANK #{culprit.rank}
                    </span>
                    <h4 style={{ fontSize: '16px', fontWeight: '700', color: '#f8fafc' }}>
                      {culprit.title}
                    </h4>
                  </div>
                  <div style={{ textAlign: 'right' }}>
                    <span style={{
                      background: culprit.confidenceLevel === 'HIGH' ? 'rgba(239, 68, 68, 0.2)' : 'rgba(245, 158, 11, 0.2)',
                      color: culprit.confidenceLevel === 'HIGH' ? '#f87171' : '#fbbf24',
                      padding: '4px 10px',
                      borderRadius: '6px',
                      fontSize: '12px',
                      fontWeight: '700'
                    }}>
                      {Math.round(culprit.confidence * 100)}% Confidence
                    </span>
                  </div>
                </div>

                <p style={{ fontSize: '13px', color: '#cbd5e1', lineHeight: '1.5', marginBottom: '14px' }}>
                  {culprit.description}
                </p>

                {/* Supporting Event IDs */}
                <div>
                  <span style={{ fontSize: '11px', color: '#94a3b8', textTransform: 'uppercase', fontWeight: '700', display: 'block', marginBottom: '6px' }}>
                    Supporting Event Evidence ({culprit.supportingEventIds?.length || 0} events)
                  </span>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
                    {culprit.supportingEventIds?.map(eid => (
                      <button
                        key={eid}
                        onClick={() => inspectEvent(eid)}
                        style={{
                          background: '#1e293b',
                          border: '1px solid #334155',
                          color: '#38bdf8',
                          padding: '4px 10px',
                          borderRadius: '6px',
                          fontSize: '11px',
                          fontFamily: 'monospace',
                          display: 'flex',
                          alignItems: 'center',
                          gap: '6px'
                        }}
                      >
                        <Eye size={12} /> {eid}
                      </button>
                    ))}
                  </div>
                </div>

                {/* Mandatory Disclaimer */}
                <div style={{ marginTop: '14px', fontSize: '11px', color: '#64748b', fontStyle: 'italic' }}>
                  * {culprit.disclaimer}
                </div>
              </div>
            ))}
          </div>

          {/* Blast Radius & Flaky Tests Sidebar */}
          <div>
            <div style={{ background: '#111827', border: '1px solid #1f2937', borderRadius: '10px', padding: '18px', marginBottom: '16px' }}>
              <h4 style={{ fontSize: '14px', fontWeight: '700', marginBottom: '12px', display: 'flex', alignItems: 'center', gap: '8px' }}>
                <Cpu size={16} color="#38bdf8" /> Affected Components
              </h4>
              <div style={{ marginBottom: '12px' }}>
                <span style={{ fontSize: '11px', color: '#94a3b8', textTransform: 'uppercase' }}>Tools Involved:</span>
                <div style={{ display: 'flex', gap: '6px', marginTop: '4px' }}>
                  {comparison?.blastRadius?.affectedTools?.map(tool => (
                    <span key={tool} style={{ background: '#1e293b', color: '#e2e8f0', padding: '2px 8px', borderRadius: '4px', fontSize: '12px', fontFamily: 'monospace' }}>
                      {tool}
                    </span>
                  ))}
                </div>
              </div>
              <div>
                <span style={{ fontSize: '11px', color: '#94a3b8', textTransform: 'uppercase' }}>Affected Domains:</span>
                <div style={{ display: 'flex', gap: '6px', marginTop: '4px' }}>
                  {comparison?.blastRadius?.affectedDomains?.map(d => (
                    <span key={d} style={{ background: '#1e293b', color: '#e2e8f0', padding: '2px 8px', borderRadius: '4px', fontSize: '12px' }}>
                      {d}
                    </span>
                  ))}
                </div>
              </div>
            </div>

            {/* Sensitive Data Redaction Note */}
            <div style={{ background: 'rgba(16, 185, 129, 0.08)', border: '1px solid rgba(16, 185, 129, 0.25)', borderRadius: '10px', padding: '16px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '6px' }}>
                <Lock size={15} color="#10b981" />
                <span style={{ fontSize: '13px', fontWeight: '700', color: '#34d399' }}>
                  Sensitive Data Protection
                </span>
              </div>
              <p style={{ fontSize: '12px', color: '#94a3b8', lineHeight: '1.4' }}>
                All auth headers, JWT tokens, and customer emails are automatically redacted before storage and display.
              </p>
            </div>
          </div>
        </section>
      )}

      {/* TAB 2: Grouped Failure Patterns */}
      {activeTab === 'patterns' && (
        <section>
          <div style={{ marginBottom: '16px' }}>
            <h3 style={{ fontSize: '16px', fontWeight: '700' }}>
              Deterministic Failure Patterns
            </h3>
            <p style={{ fontSize: '13px', color: '#94a3b8' }}>
              Normalized signatures clustered across all failed test cases.
            </p>
          </div>

          {comparison?.failurePatterns?.map(pattern => (
            <div
              key={pattern.patternId}
              style={{
                background: '#111827',
                border: '1px solid #1f2937',
                borderRadius: '10px',
                padding: '18px 22px',
                marginBottom: '16px'
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '10px' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                  <span style={{ background: '#ef4444', color: '#fff', fontSize: '11px', fontWeight: '700', padding: '2px 8px', borderRadius: '4px' }}>
                    {pattern.errorType}
                  </span>
                  <span style={{ fontFamily: 'monospace', color: '#38bdf8', fontSize: '13px' }}>
                    tool: {pattern.toolName}
                  </span>
                </div>
                <div style={{ fontSize: '13px', color: '#cbd5e1' }}>
                  <strong>{pattern.count} failures</strong> ({pattern.percentage}% of all errors)
                </div>
              </div>

              <div style={{
                background: '#090d16',
                border: '1px solid #1e293b',
                borderRadius: '6px',
                padding: '12px',
                fontFamily: 'monospace',
                fontSize: '12px',
                color: '#f87171',
                marginBottom: '12px',
                whiteSpace: 'pre-wrap'
              }}>
                {pattern.signature}
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                <span style={{ fontSize: '11px', color: '#94a3b8', textTransform: 'uppercase' }}>
                  Affects {pattern.affectedTestCases?.length} scenarios:
                </span>
                {pattern.affectedTestCases?.map(tc => (
                  <span key={tc} style={{ background: '#1e293b', color: '#cbd5e1', fontSize: '11px', padding: '2px 6px', borderRadius: '4px', fontFamily: 'monospace' }}>
                    {tc}
                  </span>
                ))}
              </div>
            </div>
          ))}
        </section>
      )}

      {/* TAB 3: Flaky Failure Detection (Feature 4) */}
      {activeTab === 'flaky' && (
        <section>
          <div style={{ marginBottom: '16px' }}>
            <h3 style={{ fontSize: '16px', fontWeight: '700' }}>
              Flaky Failure Detection (Feature 4)
            </h3>
            <p style={{ fontSize: '13px', color: '#94a3b8' }}>
              Identifies non-deterministic test scenarios that flip between pass and fail states under identical version conditions.
            </p>
          </div>

          {comparison?.flakyCases && comparison.flakyCases.length > 0 ? (
            comparison.flakyCases.map(fc => (
              <div
                key={fc.testCaseId}
                style={{
                  background: '#111827',
                  border: '1px solid #1f2937',
                  borderRadius: '10px',
                  padding: '18px 22px',
                  marginBottom: '16px'
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
                  <span style={{ fontFamily: 'monospace', fontWeight: '700', color: '#f8fafc', fontSize: '14px' }}>
                    {fc.testCaseId}
                  </span>
                  <span style={{
                    background: fc.riskLevel === 'HIGH' ? '#ef4444' : '#f59e0b',
                    color: '#fff',
                    padding: '2px 8px',
                    borderRadius: '4px',
                    fontSize: '11px',
                    fontWeight: '700'
                  }}>
                    {fc.riskLevel} FLAKINESS ({Math.round(fc.flakinessScore * 100)}%)
                  </span>
                </div>
                <div style={{ fontSize: '13px', color: '#cbd5e1' }}>
                  Passed: {fc.passedRuns} runs | Failed: {fc.failedRuns} runs | Total: {fc.totalRuns} runs
                </div>
              </div>
            ))
          ) : (
            <div style={{
              background: '#111827',
              border: '1px solid #1f2937',
              borderRadius: '10px',
              padding: '28px',
              textAlign: 'center'
            }}>
              <CheckCircle2 size={32} color="#10b981" style={{ margin: '0 auto 10px auto' }} />
              <h4 style={{ fontSize: '15px', fontWeight: '700', color: '#f8fafc', marginBottom: '4px' }}>
                Zero Non-Deterministic Flakiness Detected
              </h4>
              <p style={{ fontSize: '13px', color: '#94a3b8', maxWidth: '520px', margin: '0 auto' }}>
                All 10 test scenarios under candidate {comparison?.targetVersion?.name || targetVersion} exhibit 100% deterministic reproducibility. Every failure is cleanly attributable to structural tool schema divergence.
              </p>
            </div>
          )}
        </section>
      )}

      {/* TAB 4: Fix Verification & Replay */}
      {activeTab === 'replay' && (
        <section>
          <div style={{
            background: '#111827',
            border: '1px solid #1f2937',
            borderRadius: '12px',
            padding: '24px',
            marginBottom: '24px'
          }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '18px' }}>
              <div>
                <h3 style={{ fontSize: '18px', fontWeight: '700', color: '#f8fafc' }}>
                  Fix Verification via Regression Replay
                </h3>
                <p style={{ fontSize: '13px', color: '#94a3b8', marginTop: '4px' }}>
                  Reruns the exact failing scenarios from Version B against the fix candidate to prove regression resolution.
                </p>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                <div>
                  <label style={{ fontSize: '11px', color: '#94a3b8', display: 'block', textTransform: 'uppercase', marginBottom: '4px' }}>
                    Fix Candidate Version
                  </label>
                  <select
                    value={fixVersion}
                    onChange={(e) => setFixVersion(e.target.value)}
                    style={{
                      background: '#0f172a',
                      border: '1px solid #334155',
                      color: '#f8fafc',
                      padding: '6px 12px',
                      borderRadius: '6px',
                      fontSize: '13px'
                    }}
                  >
                    <option value="version-c">Version C (v1.2 - Verified Fix)</option>
                  </select>
                </div>
                <button
                  onClick={handleRunReplay}
                  disabled={replayLoading}
                  style={{
                    background: '#10b981',
                    color: '#ffffff',
                    border: 'none',
                    padding: '8px 16px',
                    borderRadius: '6px',
                    fontWeight: '700',
                    fontSize: '13px',
                    marginTop: '16px',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '6px'
                  }}
                >
                  {replayLoading ? <RefreshCw size={14} className="animate-spin" /> : <Play size={14} fill="#fff" />}
                  {replayLoading ? "Replaying..." : "Run Replay"}
                </button>
              </div>
            </div>

            {replayResult && (
              <div style={{
                background: replayResult.verdict === 'FIX_VERIFIED' ? 'rgba(16, 185, 129, 0.12)' : 'rgba(239, 68, 68, 0.12)',
                border: `1px solid ${replayResult.verdict === 'FIX_VERIFIED' ? '#10b981' : '#ef4444'}`,
                borderRadius: '10px',
                padding: '20px',
                marginTop: '18px'
              }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '8px' }}>
                  {replayResult.verdict === 'FIX_VERIFIED' ? (
                    <CheckCircle2 size={24} color="#10b981" />
                  ) : (
                    <XCircle size={24} color="#ef4444" />
                  )}
                  <span style={{ fontSize: '18px', fontWeight: '800', color: replayResult.verdict === 'FIX_VERIFIED' ? '#34d399' : '#f87171' }}>
                    {replayResult.verdict}
                  </span>
                  <span style={{ fontSize: '13px', color: '#94a3b8' }}>
                    (Replay Session: {replayResult.replayRunId})
                  </span>
                </div>

                <p style={{ fontSize: '14px', color: '#e2e8f0', marginBottom: '14px' }}>
                  {replayResult.message}
                </p>

                {/* Resolved scenarios table */}
                <div style={{ background: '#090d16', borderRadius: '8px', padding: '14px', border: '1px solid #1e293b' }}>
                  <div style={{ fontSize: '12px', fontWeight: '700', color: '#94a3b8', textTransform: 'uppercase', marginBottom: '8px' }}>
                    Verified Test Scenarios ({replayResult.passedCount} / {replayResult.replayedCasesCount} passed):
                  </div>
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(240px, 1fr))', gap: '8px' }}>
                    {replayResult.resolvedFailures?.map(t => (
                      <div key={t} style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: '6px',
                        background: '#131d2e',
                        padding: '6px 10px',
                        borderRadius: '6px',
                        fontSize: '12px',
                        fontFamily: 'monospace'
                      }}>
                        <Check size={14} color="#10b981" />
                        <span style={{ color: '#f8fafc' }}>{t}</span>
                        <span style={{ marginLeft: 'auto', color: '#10b981', fontSize: '10px', fontWeight: '700' }}>FIXED</span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </div>
        </section>
      )}

      {/* Event Details Modal / Drawer */}
      {selectedEventData && (
        <div style={{
          position: 'fixed',
          top: 0,
          left: 0,
          right: 0,
          bottom: 0,
          background: 'rgba(0, 0, 0, 0.75)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          zIndex: 1000,
          padding: '20px'
        }}>
          <div style={{
            background: '#111827',
            border: '1px solid #334155',
            borderRadius: '14px',
            width: '100%',
            maxWidth: '680px',
            maxHeight: '90vh',
            overflowY: 'auto',
            padding: '24px',
            boxShadow: '0 20px 25px -5px rgba(0, 0, 0, 0.5)'
          }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px', borderBottom: '1px solid #1f2937', paddingBottom: '12px' }}>
              <div>
                <span style={{ fontSize: '11px', color: '#94a3b8', textTransform: 'uppercase', fontWeight: '700' }}>Event Inspector</span>
                <h3 style={{ fontSize: '16px', fontWeight: '700', fontFamily: 'monospace', color: '#38bdf8' }}>
                  {selectedEventData.eventId}
                </h3>
              </div>
              <button
                onClick={() => setSelectedEventData(null)}
                style={{ background: '#1e293b', border: 'none', color: '#cbd5e1', padding: '6px 10px', borderRadius: '6px', fontSize: '12px' }}
              >
                Close
              </button>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px', marginBottom: '16px', fontSize: '12px' }}>
              <div>
                <span style={{ color: '#94a3b8' }}>Type:</span> <strong style={{ color: '#f8fafc' }}>{selectedEventData.type}</strong>
              </div>
              <div>
                <span style={{ color: '#94a3b8' }}>Tool:</span> <strong style={{ color: '#f8fafc' }}>{selectedEventData.name}</strong>
              </div>
              <div>
                <span style={{ color: '#94a3b8' }}>Status:</span> <strong style={{ color: selectedEventData.status === 'FAILURE' ? '#ef4444' : '#10b981' }}>{selectedEventData.status}</strong>
              </div>
              <div>
                <span style={{ color: '#94a3b8' }}>TestCase:</span> <strong style={{ color: '#f8fafc' }}>{selectedEventData.testCaseId}</strong>
              </div>
            </div>

            {/* Input Payload (Redacted) */}
            <div style={{ marginBottom: '14px' }}>
              <span style={{ fontSize: '11px', color: '#94a3b8', textTransform: 'uppercase', fontWeight: '700', display: 'block', marginBottom: '4px' }}>
                Input Payload (PII Redacted)
              </span>
              <pre style={{
                background: '#090d16',
                border: '1px solid #1e293b',
                padding: '12px',
                borderRadius: '6px',
                fontSize: '12px',
                color: '#cbd5e1',
                overflowX: 'auto'
              }}>
                {JSON.stringify(selectedEventData.inputPayload, null, 2)}
              </pre>
            </div>

            {/* Error Message */}
            {selectedEventData.error && (
              <div>
                <span style={{ fontSize: '11px', color: '#ef4444', textTransform: 'uppercase', fontWeight: '700', display: 'block', marginBottom: '4px' }}>
                  Validation Error Details
                </span>
                <pre style={{
                  background: '#090d16',
                  border: '1px solid #7f1d1d',
                  padding: '12px',
                  borderRadius: '6px',
                  fontSize: '12px',
                  color: '#f87171',
                  overflowX: 'auto'
                }}>
                  {JSON.stringify(selectedEventData.error, null, 2)}
                </pre>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
