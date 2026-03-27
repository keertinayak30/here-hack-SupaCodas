// ============================================================================
// Sidebar Component
// ============================================================================
import type { Place, SidebarTab } from '../App'

type Props = {
  tab: SidebarTab
  setTab: (t: SidebarTab) => void
  stats: any
  analyticsData: any
  places: Place[]
  reviewQueue: Place[]
  reviewStats: any
  layers: Record<string, any>
  enabledLayers: Set<string>
  toggleLayer: (name: string) => void
  statusFilter: string | null
  setStatusFilter: (s: string | null) => void
  showVisualsOnly: boolean
  setShowVisualsOnly: (v: boolean) => void
  searchQuery: string
  setSearchQuery: (q: string) => void
  pipelineRunning: boolean
  pipelineEvents: any[]
  nlpQuery: string
  setNlpQuery: (q: string) => void
  nlpLoading: boolean
  nlpInterpretation: string
  nlpReason: string
  nlpUsedModel: string
  nlpResultCount: number
  nlpMode: boolean
  onRunNlpSearch: () => void
  onClearNlpMode: () => void
  onPlaceClick: (place: Place) => void
  onReviewAction: (index: number, action: string) => void
  hasResults: boolean
}

const STATUS_LABELS: Record<string, string> = {
  active: 'Active',
  new_place: 'New Place',
  closed: 'Closed',
  rebranded: 'Rebranded',
  uncertain: 'Uncertain',
}

const STATUS_COLORS: Record<string, string> = {
  active: '#22c55e',
  new_place: '#3b82f6',
  closed: '#ef4444',
  rebranded: '#a855f7',
  uncertain: '#eab308',
}

export default function Sidebar(props: Props) {
  const { tab, setTab, stats, analyticsData, places, reviewQueue, reviewStats,
    layers, enabledLayers, toggleLayer, statusFilter, setStatusFilter,
    showVisualsOnly, setShowVisualsOnly, searchQuery, setSearchQuery, pipelineRunning, pipelineEvents,
    nlpQuery, setNlpQuery, nlpLoading, nlpInterpretation, nlpReason, nlpUsedModel, nlpResultCount, nlpMode, onRunNlpSearch, onClearNlpMode,
    onPlaceClick, onReviewAction, hasResults } = props

  return (
    <div className="sidebar">
      <div className="sidebar-tabs">
        {(['dashboard', 'places', 'review', 'layers', 'pipeline', 'nlp'] as SidebarTab[]).map(t => (
          <button
            key={t}
            className={`sidebar-tab ${tab === t ? 'active' : ''}`}
            onClick={() => setTab(t)}
          >
            {t === 'dashboard' ? '📊' : t === 'places' ? '📍' : t === 'review' ? '✅' : t === 'layers' ? '🗂️' : t === 'pipeline' ? '⚡' : '🧠'}
            <br />{t.charAt(0).toUpperCase() + t.slice(1)}
          </button>
        ))}
      </div>

      <div className="sidebar-content">
        {tab === 'dashboard' && <DashboardTab stats={stats} analyticsData={analyticsData} hasResults={hasResults} />}
        {tab === 'places' && (
          <PlacesTab
            places={places} statusFilter={statusFilter} setStatusFilter={setStatusFilter}
            showVisualsOnly={showVisualsOnly}
            setShowVisualsOnly={setShowVisualsOnly}
            searchQuery={searchQuery} setSearchQuery={setSearchQuery}
            onPlaceClick={onPlaceClick}
          />
        )}
        {tab === 'review' && (
          <ReviewTab queue={reviewQueue} stats={reviewStats} onAction={onReviewAction} />
        )}
        {tab === 'layers' && (
          <LayersTab layers={layers} enabledLayers={enabledLayers} toggleLayer={toggleLayer} />
        )}
        {tab === 'pipeline' && (
          <PipelineTab running={pipelineRunning} events={pipelineEvents} />
        )}
        {tab === 'nlp' && (
          <NlpTab
            query={nlpQuery}
            setQuery={setNlpQuery}
            loading={nlpLoading}
            interpretation={nlpInterpretation}
            reason={nlpReason}
            usedModel={nlpUsedModel}
            resultCount={nlpResultCount}
            nlpMode={nlpMode}
            onRun={onRunNlpSearch}
            onClear={onClearNlpMode}
          />
        )}
      </div>
    </div>
  )
}

// ── Dashboard Tab ──────────────────────────────────────────────────────────
function DashboardTab({ stats, analyticsData, hasResults }: { stats: any; analyticsData: any; hasResults: boolean }) {
  const statuses = analyticsData?.statuses || {}
  return (
    <div>
      <h3 style={{ marginBottom: 12, fontSize: 14 }}>Overview</h3>
      <div className="summary-grid">
        <div className="summary-card">
          <div className="label">Baseline POIs</div>
          <div className="value" style={{ color: 'var(--cyan)' }}>{stats?.total?.toLocaleString() || '—'}</div>
        </div>
        <div className="summary-card">
          <div className="label">Classified</div>
          <div className="value">{analyticsData?.total_classified || '—'}</div>
        </div>
        <div className="summary-card">
          <div className="label">New Places</div>
          <div className="value" style={{ color: STATUS_COLORS.new_place }}>{statuses.new_place || 0}</div>
        </div>
        <div className="summary-card">
          <div className="label">Closed</div>
          <div className="value" style={{ color: STATUS_COLORS.closed }}>{statuses.closed || 0}</div>
        </div>
        <div className="summary-card">
          <div className="label">Rebranded</div>
          <div className="value" style={{ color: STATUS_COLORS.rebranded }}>{statuses.rebranded || 0}</div>
        </div>
        <div className="summary-card">
          <div className="label">Uncertain</div>
          <div className="value" style={{ color: STATUS_COLORS.uncertain }}>{statuses.uncertain || 0}</div>
        </div>
        <div className="summary-card">
          <div className="label">Active</div>
          <div className="value" style={{ color: STATUS_COLORS.active }}>{statuses.active || 0}</div>
        </div>
        <div className="summary-card">
          <div className="label">Review Queue</div>
          <div className="value" style={{ color: 'var(--orange)' }}>{analyticsData?.review_queue_size || 0}</div>
        </div>
      </div>

      {!hasResults && (
        <div style={{ textAlign: 'center', padding: 24, color: 'var(--text-muted)' }}>
          <p style={{ fontSize: 13, marginBottom: 8 }}>No pipeline results yet.</p>
          <p style={{ fontSize: 12 }}>Click <b>"▶ Run Pipeline"</b> to start the agentic analysis.</p>
        </div>
      )}

      {hasResults && analyticsData?.source_contribution && (
        <>
          <h3 style={{ margin: '16px 0 8px', fontSize: 14 }}>Source Contributions</h3>
          {Object.entries(analyticsData.source_contribution as Record<string, number>)
            .sort(([, a], [, b]) => (b as number) - (a as number))
            .map(([src, count]) => {
              const max = Math.max(...Object.values(analyticsData.source_contribution as Record<string, number>).map(Number))
              const pct = max > 0 ? ((count as number) / max) * 100 : 0
              return (
                <div className="chart-bar-row" key={src}>
                  <div className="chart-bar-label">{src.replace(/_/g, ' ')}</div>
                  <div className="chart-bar-track">
                    <div className="chart-bar-fill" style={{ width: `${pct}%`, background: 'var(--accent)' }} />
                  </div>
                  <div className="chart-bar-count">{count as number}</div>
                </div>
              )
            })}
        </>
      )}

      {stats?.layers && (
        <>
          <h3 style={{ margin: '16px 0 8px', fontSize: 14 }}>Baseline Layers</h3>
          {Object.entries(stats.layers as Record<string, number>)
            .sort(([, a], [, b]) => (b as number) - (a as number))
            .map(([layer, count]) => {
              const max = Math.max(...Object.values(stats.layers as Record<string, number>).map(Number))
              const pct = max > 0 ? ((count as number) / max) * 100 : 0
              return (
                <div className="chart-bar-row" key={layer}>
                  <div className="chart-bar-label">{layer}</div>
                  <div className="chart-bar-track">
                    <div className="chart-bar-fill" style={{ width: `${pct}%`, background: 'var(--cyan)' }} />
                  </div>
                  <div className="chart-bar-count">{count as number}</div>
                </div>
              )
            })}
        </>
      )}
    </div>
  )
}

// ── Places Tab ─────────────────────────────────────────────────────────────
function PlacesTab({ places, statusFilter, setStatusFilter, showVisualsOnly, setShowVisualsOnly, searchQuery, setSearchQuery, onPlaceClick }: {
  places: Place[]; statusFilter: string | null; setStatusFilter: (s: string | null) => void;
  showVisualsOnly: boolean; setShowVisualsOnly: (v: boolean) => void;
  searchQuery: string; setSearchQuery: (q: string) => void; onPlaceClick: (p: Place) => void;
}) {
  return (
    <div>
      <input
        className="search-input"
        placeholder="Search places..."
        value={searchQuery}
        onChange={e => setSearchQuery(e.target.value)}
      />
      <div className="filter-bar">
        <span
          className={`filter-chip ${!statusFilter ? 'active' : ''}`}
          onClick={() => setStatusFilter(null)}
        >All</span>
        {Object.entries(STATUS_LABELS).map(([key, label]) => (
          <span
            key={key}
            className={`filter-chip ${statusFilter === key ? 'active' : ''}`}
            onClick={() => setStatusFilter(statusFilter === key ? null : key)}
          >{label}</span>
        ))}
        <span
          className={`filter-chip ${showVisualsOnly ? 'active' : ''}`}
          onClick={() => setShowVisualsOnly(!showVisualsOnly)}
        >📷 Images</span>
      </div>
      <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 8 }}>
        Showing {places.length} places
      </div>
      <div className="place-list">
        {places.slice(0, 200).map((p, i) => (
          <div key={i} className="place-item" onClick={() => onPlaceClick(p)}>
            <div className="place-name">
              {p.image_url ? '📷 ' : ''}
              {p.detected_name || p.name || 'Unknown'}
              <span className={`badge badge-${p.status || 'uncertain'}`} style={{ marginLeft: 8 }}>
                {STATUS_LABELS[p.status || 'uncertain'] || p.status}
              </span>
            </div>
            <div className="place-meta">
              <span>{p.category || p.source_layer}</span>
              <span>{Math.round((p.confidence || 0) * 100)}% conf</span>
              <span>{p.source_count || 0} sources</span>
            </div>
          </div>
        ))}
        {places.length === 0 && (
          <div style={{ textAlign: 'center', padding: 24, color: 'var(--text-muted)', fontSize: 12 }}>
            No places found. Run the pipeline first.
          </div>
        )}
      </div>
    </div>
  )
}

// ── Review Tab ─────────────────────────────────────────────────────────────
function ReviewTab({ queue, stats, onAction }: {
  queue: Place[]; stats: any; onAction: (i: number, action: string) => void;
}) {
  return (
    <div>
      <h3 style={{ marginBottom: 8, fontSize: 14 }}>Review Queue</h3>
      {stats && (
        <div className="summary-grid" style={{ marginBottom: 12 }}>
          <div className="summary-card">
            <div className="label">Total</div>
            <div className="value">{stats.total || 0}</div>
          </div>
          <div className="summary-card">
            <div className="label">Pending</div>
            <div className="value" style={{ color: 'var(--orange)' }}>{stats.pending || 0}</div>
          </div>
          <div className="summary-card">
            <div className="label">Reviewed</div>
            <div className="value" style={{ color: 'var(--green)' }}>{stats.reviewed || 0}</div>
          </div>
        </div>
      )}
      {queue.map((item, i) => (
        <div key={i} className="review-item">
          <div className="review-name">
            {item.detected_name || item.name || 'Unknown'}
            <span className={`badge badge-${item.status || 'uncertain'}`} style={{ marginLeft: 8 }}>
              {STATUS_LABELS[item.status || 'uncertain'] || item.status}
            </span>
            {item.priority && <span style={{ fontSize: 10, color: 'var(--text-muted)', marginLeft: 6 }}>P{item.priority}</span>}
          </div>
          <div className="review-reason">{item.review_reason || item.evidence_summary || 'Needs review'}</div>
          {item.evidence_summary && <div style={{ fontSize: 11, color: 'var(--text-secondary)', marginBottom: 6 }}>{item.evidence_summary}</div>}
          <div className="review-actions">
            <button className="btn btn-sm btn-green" onClick={() => onAction(i, 'approve_new')}>✓ New</button>
            <button className="btn btn-sm btn-red" onClick={() => onAction(i, 'approve_closed')}>✗ Closed</button>
            <button className="btn btn-sm btn-purple" onClick={() => onAction(i, 'approve_rebrand')}>↻ Rebrand</button>
            <button className="btn btn-sm btn-outline" onClick={() => onAction(i, 'mark_active')}>Active</button>
            <button className="btn btn-sm btn-outline" onClick={() => onAction(i, 'need_more_evidence')}>Need More</button>
          </div>
        </div>
      ))}
      {queue.length === 0 && (
        <div style={{ textAlign: 'center', padding: 24, color: 'var(--text-muted)', fontSize: 12 }}>
          No items in review queue.
        </div>
      )}
    </div>
  )
}

// ── Layers Tab ─────────────────────────────────────────────────────────────
function LayersTab({ layers, enabledLayers, toggleLayer }: {
  layers: Record<string, any>; enabledLayers: Set<string>; toggleLayer: (n: string) => void;
}) {
  return (
    <div>
      <h3 style={{ marginBottom: 12, fontSize: 14 }}>GeoJSON Layers</h3>
      <p style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 12 }}>
        Toggle baseline layers from the OSM dataset on the map.
      </p>
      {Object.entries(layers).map(([name, gj]) => (
        <label key={name} className="layer-toggle">
          <input
            type="checkbox"
            checked={enabledLayers.has(name)}
            onChange={() => toggleLayer(name)}
          />
          <span>{name}</span>
          <span className="layer-count">{(gj as any)?.features?.length || 0}</span>
        </label>
      ))}
      {Object.keys(layers).length === 0 && (
        <div style={{ textAlign: 'center', padding: 24, color: 'var(--text-muted)', fontSize: 12 }}>
          Loading layers...
        </div>
      )}
    </div>
  )
}

// ── Pipeline Tab ───────────────────────────────────────────────────────────
function PipelineTab({ running, events }: { running: boolean; events: any[] }) {
  return (
    <div>
      <h3 style={{ marginBottom: 12, fontSize: 14 }}>
        Pipeline {running && <span className="spinner" style={{ display: 'inline-block', marginLeft: 8 }} />}
      </h3>
      {running && (
        <div className="progress-bar">
          <div className="progress-fill" style={{ width: '60%' }} />
        </div>
      )}
      <div className="event-log">
        {events.map((evt, i) => (
          <div key={i} className="event-entry">
            <span className="event-stage">[{evt.stage}]</span>{' '}
            <span className={`event-status-${evt.status}`}>{evt.status}</span>{' '}
            <span>{evt.message}</span>
          </div>
        ))}
        {events.length === 0 && !running && (
          <div style={{ color: 'var(--text-muted)', fontSize: 12 }}>
            Pipeline not running. Click "▶ Run Pipeline" to start.
          </div>
        )}
      </div>
    </div>
  )
}

// ── NLP Tab ───────────────────────────────────────────────────────────────
function NlpTab({
  query, setQuery, loading, interpretation, reason, usedModel, resultCount, nlpMode, onRun, onClear,
}: {
  query: string
  setQuery: (q: string) => void
  loading: boolean
  interpretation: string
  reason: string
  usedModel: string
  resultCount: number
  nlpMode: boolean
  onRun: () => void
  onClear: () => void
}) {
  return (
    <div>
      <h3 style={{ marginBottom: 10, fontSize: 14 }}>Semantic Search</h3>
      <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 8 }}>
        Ask naturally: "veg restaurant near orchard", "hotel near marina bay", etc.
      </div>
      <textarea
        className="search-input"
        placeholder="Type your query..."
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        rows={3}
        style={{ resize: 'vertical', marginBottom: 8 }}
      />
      <div style={{ display: 'flex', gap: 8, marginBottom: 10 }}>
        <button className="btn btn-primary" onClick={onRun} disabled={loading || !query.trim()}>
          {loading ? 'Searching...' : '🔎 Search with NLP'}
        </button>
        {nlpMode && (
          <button className="btn btn-outline" onClick={onClear}>Clear</button>
        )}
      </div>
      <div style={{
        background: 'var(--bg-primary)', border: '1px solid var(--border)',
        borderRadius: 8, padding: 10, fontSize: 12,
      }}>
        <div style={{ marginBottom: 4 }}>
          <strong>Matches:</strong> {resultCount}
        </div>
        <div style={{ marginBottom: 4 }}>
          <strong>Model:</strong> {usedModel}
        </div>
        {interpretation && (
          <div style={{ marginBottom: 4 }}>
            <strong>Intent:</strong> {interpretation}
          </div>
        )}
        {reason && (
          <div style={{ color: 'var(--text-secondary)' }}>
            <strong>Why:</strong> {reason}
          </div>
        )}
      </div>
    </div>
  )
}
