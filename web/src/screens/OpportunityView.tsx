'use client';
/**
 * One opportunity area (v4, D248): one big lavender card holding the name (a coral dot, the
 * last words in bold), what it is, the score ring, "Start in Studio" with a heart (save) beside
 * it, and what the score is made of as rows you open one at a time: how it fits you, past
 * content, timing, audience and room to stand out, each with its own score out of 10. Below the
 * card, what's trending in the niche, and "Not for me".
 */
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { ErrorNote, Loading, SectionTitle } from '@/components/Chrome';
import { Icon } from '@/components/Icon';
import { api, type S } from '@/lib/api';
import { useOpportunity } from '@/lib/hooks';
import { useApp } from '@/state/app';

/** The score's parts, in the design's words. */
const PART_NAME: Record<string, string> = { F: 'Past content fit', T: 'Timing / trend', D: 'Audience relevancy', O: 'Room to stand out' };
const PART_ORDER = ['F', 'T', 'D', 'O'];
const out10 = (v: number) => Math.max(0, Math.min(10, Math.round(v * 10)));

export function OpportunityView({ id, saved, onToggleSave }: { id: string; saved: boolean; onToggleSave: () => void }) {
  const q = useOpportunity(id);
  const s = useApp();
  const qc = useQueryClient();
  const [open, setOpen] = useState<string>('fit');
  const start = useMutation({
    mutationFn: () => api<S['ProjectStarted']>('/projects', { body: { opportunity_id: id } }),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ['me'] });
      s.openProject(r.project_id);
    },
  });
  const dismiss = useMutation({
    mutationFn: () => api<void>(`/opportunities/${id}/dismiss`, { body: {} }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['opps'] });
      s.showToast('Dismissed. Curo won’t show it again.');
      s.openOpp(null);
    },
  });

  if (q.isLoading) return <Loading />;
  if (q.error || !q.data) return <ErrorNote error={q.error} onRetry={() => q.refetch()} />;
  const o = q.data;
  const words = o.name.split(' ');
  const lead = words.length > 1 ? words[0] : '';
  const rest = words.length > 1 ? words.slice(1).join(' ') : o.name;
  const parts = [...o.parts].sort((a, b) => PART_ORDER.indexOf(a.key) - PART_ORDER.indexOf(b.key));
  const byKey = Object.fromEntries(o.parts.map((p) => [p.key, p]));
  // "How it fits you" = how well it suits this creator: their past content and their audience.
  const fitParts = ['F', 'D'].map((k) => byKey[k]).filter(Boolean);
  const fitScore = fitParts.length ? out10(fitParts.reduce((a, p) => a + p.value, 0) / fitParts.length) : null;
  const fit = o.fit as { k: string; t: string }[];

  const rows: { key: string; name: string; score: number | null; body: React.ReactNode }[] = [
    {
      key: 'fit',
      name: 'How it fits you',
      score: fitScore,
      body: fit.length ? (
        <ul className="acc-list">
          {fit.map((f) => (
            <li key={f.k}>{f.t}</li>
          ))}
        </ul>
      ) : (
        <p>Curo is still learning how this fits you.</p>
      ),
    },
    ...parts.map((p) => ({
      key: p.key,
      name: PART_NAME[p.key] ?? p.name,
      score: out10(p.value),
      body: (
        <ul className="acc-list">
          {p.facts.map((f) => (
            <li key={f}>{f}</li>
          ))}
        </ul>
      ),
    })),
  ];

  return (
    <>
      <section className="opp-detail" aria-labelledby="opp-title">
        <div className="opp-detail-top">
          <h1 id="opp-title" className="opp-detail-title">
            <i className="dot" aria-hidden="true" />
            <span>
              {lead ? `${lead} ` : ''}
              <b>{rest}</b>
            </span>
          </h1>
          <span className="tag" style={{ marginLeft: 22 }}>
            {o.tag}
            {o.window_ends_on ? ` · until ${new Date(o.window_ends_on).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}` : ''}
          </span>
        </div>
        <div className="opp-detail-mid">
          <p className="opp-detail-desc">{o.description}</p>
          <span className="opp-detail-ring">
            <span className="ring big-ring" role="img" aria-label={`Opportunity score: ${o.score_shown} of 10`}>
              <BigRing value={o.score_shown} />
            </span>
          </span>
        </div>
        <div className="row" style={{ gap: 12, marginTop: 8 }}>
          <button className="btn" style={{ flex: 1 }} onClick={() => start.mutate()} disabled={start.isPending}>
            {start.isPending ? 'Starting…' : 'Start in Studio'} <Icon name="arrowRight" size={20} strokeWidth={2} />
          </button>
          <button className={`square-btn${saved ? ' on' : ''}`} onClick={onToggleSave} aria-pressed={saved} aria-label={saved ? 'Remove from saved' : 'Save for later'}>
            <Icon name="heart" size={22} strokeWidth={1.8} filled={saved} />
          </button>
        </div>

        <div className="accordion">
          {rows.map((r) => {
            const on = open === r.key;
            return (
              <div key={r.key} className={`acc${on ? ' on' : ''}`}>
                <button className="acc-head" aria-expanded={on} onClick={() => setOpen(on ? '' : r.key)}>
                  <span className="acc-sign" aria-hidden="true">
                    <Icon name={on ? 'minus' : 'plus'} size={20} strokeWidth={2.4} />
                  </span>
                  <span className="acc-name">{r.name}</span>
                  {r.score !== null ? (
                    <span className="pill-score" aria-label={`${r.score} of 10`}>
                      {r.score}/10
                    </span>
                  ) : null}
                </button>
                {on ? <div className="acc-body">{r.body}</div> : null}
              </div>
            );
          })}
        </div>
      </section>

      {(o.trending ?? []).length ? (
        <>
          <SectionTitle title="Trending in your niche" bold="your niche" small />
          <div className="rows">
            {(o.trending ?? []).map((t) => (
              <div key={t.name} className="list-row">
                <span className="dot" aria-hidden="true" />
                <span className="grow">
                  <strong>{t.name}</strong>
                  <small>{t.why_rising}</small>
                </span>
                <span className="tag peach">{t.saturation === 'unknown' ? 'new' : t.saturation}</span>
              </div>
            ))}
          </div>
        </>
      ) : null}

      <button className="text-btn" style={{ marginTop: 24 }} onClick={() => dismiss.mutate()} disabled={dismiss.isPending}>
        Not for me
      </button>
    </>
  );
}

/** The detail page's big ring: a thick coral arc, the number large and "/10" small. */
function BigRing({ value }: { value: number }) {
  const size = 150;
  const w = 14;
  const r = (size - w) / 2;
  const c = 2 * Math.PI * r;
  const v = Math.max(0, Math.min(10, value));
  return (
    <>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--light-grey)" strokeWidth={w} />
        <circle
          className="ring-arc"
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke="var(--coral)"
          strokeWidth={w}
          strokeLinecap="round"
          strokeDasharray={c}
          strokeDashoffset={c * (1 - v / 10)}
          transform={`rotate(-90 ${size / 2} ${size / 2})`}
        />
      </svg>
      <span className="ring-num" aria-hidden="true">
        <span className="big">{Math.round(value)}</span>
        <small>/10</small>
      </span>
    </>
  );
}
