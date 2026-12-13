'use client';
/**
 * Home (v4, "soft editorial", D248): one calm scroll, led by type rather than boxes.
 * 1. • Opportunity Area: a carousel of lavender and peach cards, each with a coral heart (save)
 *    on its corner and a score ring over its edge; tap → the opportunity
 * 2. • Trending for you: a smaller carousel (tap → detail with "Make this my way")
 * 3. • Your followers: the four personas, ranked (tap → detail sheet)
 * 4. • They want more of: each persona's asks, one tap starts a Studio project
 * 5. • Creator Recap: the latest recap and four numbers
 * Each section loads on its own: a skeleton while loading, a retry card if it fails.
 */
import { useMutation, useQueryClient } from '@tanstack/react-query';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';

import { Carousel } from '@/components/Carousel';
import { Arrow, Chip, Ring, SectionTitle } from '@/components/Chrome';
import { ProgressStrip } from '@/components/FirstRun';
import { Icon } from '@/components/Icon';
import { Overlay } from '@/components/Overlay';
import { PersonaPodium, WantsPanel } from '@/components/Personas';
import { api, type S } from '@/lib/api';
import { useLatestRecap, useMe, useOnboardingStatus, useOpportunities, useSaveOpportunity, useTrends } from '@/lib/hooks';
import { toneAt } from '@/lib/palette';
import { LATER_KEY } from '@/lib/session';
import { useApp } from '@/state/app';

function useStartProject() {
  const s = useApp();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (idea: string) => api<S['ProjectStarted']>('/projects', { body: { idea_text: idea } }),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ['me'] });
      s.openProject(r.project_id);
    },
  });
}

function SectionError({ title, bold, onRetry }: { title: string; bold?: string; onRetry: () => void }) {
  return (
    <section aria-label={title}>
      <SectionTitle title={title} bold={bold} />
      <div className="card peach" role="alert">
        <p>This section didn’t load.</p>
        <button className="btn small" style={{ marginTop: 10 }} onClick={onRetry}>
          Try again
        </button>
      </div>
    </section>
  );
}

export function HomeView() {
  const me = useMe();
  const [remind, setRemind] = useState(false);

  useEffect(() => {
    if (!me.data?.is_anonymous) return setRemind(false);
    try {
      // "Maybe later" this visit: remind on the next one.
      setRemind(sessionStorage.getItem(LATER_KEY) !== '1');
    } catch {
      setRemind(true);
    }
  }, [me.data?.is_anonymous]);

  return (
    <>
      {remind ? (
        <div className="banner" role="note">
          <span className="banner-main">
            <strong>Save your account</strong>
            <small>Unsaved accounts go after 30 days.</small>
          </span>
          <Link href="/save" className="btn small">
            Save
          </Link>
          <button className="circle sm" onClick={() => setRemind(false)} aria-label="Later">
            <Icon name="close" size={16} strokeWidth={2} />
          </button>
        </div>
      ) : null}

      <OpportunitySection />
      <TrendSection />
      <PersonaPodium />
      <WantsPanel />
      <RecapSection />
    </>
  );
}

// ---------------------------------------------------------------------- Creator Recap

function RecapSection() {
  const router = useRouter();
  const q = useLatestRecap();
  const r = q.data;
  const building = q.isSuccess && (!r || r.status === 'building');
  const status = useOnboardingStatus(building);
  const title = 'Your Creator Recap';
  const bold = 'Creator Recap';
  if (q.isLoading) {
    return (
      <section aria-label={title}>
        <SectionTitle title={title} bold={bold} />
        <div className="skeleton" />
      </section>
    );
  }
  if (q.error) return <SectionError title={title} bold={bold} onRetry={() => q.refetch()} />;
  if (!r || r.status !== 'ready') {
    return (
      <section aria-label={title}>
        <SectionTitle title={title} bold={bold} />
        <div className="card peach recap-card">
          <Chip tone="white">On its way</Chip>
          <h3 className="title-serif" style={{ margin: '14px 0 10px' }}>
            Your recap is being made
          </h3>
          <ProgressStrip status={status.data} />
        </div>
      </section>
    );
  }
  const open = (slide?: string) => {
    const i = slide ? (r.slides ?? []).findIndex((x) => x.slide_id === slide) : 0;
    router.push(`/recap?id=${r.id}${i > 0 ? `&slide=${i}` : ''}`);
  };
  return (
    <section aria-label="Insights: your Creator Recap">
      <SectionTitle
        title={title}
        bold={bold}
        aside={
          <Link href="/recaps" className="see-all">
            All recaps
          </Link>
        }
      />
      <div className="card peach recap-card">
        <button className="recap-top" onClick={() => open()} aria-label={`Play your recap: ${r.period_label}`}>
          <span className="row" style={{ gap: 8 }}>
            <Chip tone="white">{r.period_label}</Chip>
            {r.is_new ? <span className="new-badge">New</span> : null}
          </span>
          {r.creator_level ? <span className="recap-level">{r.creator_level}</span> : null}
          <h3 className="title-serif">{r.archetype ?? 'Your recap'}</h3>
          <span className="play-fab" aria-hidden="true">
            <Icon name="play" size={18} />
          </span>
        </button>
        <div className="stat-grid">
          {(r.stats ?? []).slice(0, 4).map((st) => (
            <button key={st.slide} className="stat-tile" onClick={() => open(st.slide)} aria-label={`${st.value} ${st.label}: open this slide`}>
              <b>{st.value}</b>
              <span>{st.label}</span>
            </button>
          ))}
        </div>
      </div>
    </section>
  );
}

// ---------------------------------------------------------------------- Opportunity areas

function OpportunitySection() {
  const s = useApp();
  const q = useOpportunities();
  const save = useSaveOpportunity();
  const title = 'Opportunity Area';
  if (q.isLoading) {
    return (
      <section aria-label={title}>
        <SectionTitle title={title} level={1} />
        <div className="skeleton" style={{ height: 300 }} />
      </section>
    );
  }
  if (q.error) return <SectionError title={title} onRetry={() => q.refetch()} />;
  const list = q.data ?? [];
  const savedNow = (o: S['OpportunityCard']) => (save.isPending && save.variables?.id === o.id ? save.variables.save : !!o.saved);
  return (
    <section aria-label="Opportunity areas">
      <SectionTitle title={title} level={1} />
      {list.length === 0 ? (
        <div className="card">
          <p className="muted">Opportunity areas appear after Curo’s first nightly run on your reels.</p>
        </div>
      ) : (
        <Carousel label="Opportunity areas" className="opp-carousel">
          {list.map((o, i) => {
            const on = savedNow(o);
            return (
              <div key={o.id} className={`opp-card tone-${toneAt(i)}`}>
                <button
                  className="fab-heart"
                  aria-pressed={on}
                  aria-label={on ? `Remove ${o.name} from saved` : `Save ${o.name}`}
                  onClick={() =>
                    save.mutate(
                      { id: o.id, save: !on },
                      { onSuccess: (_d, v) => s.showToast(v.save ? 'Saved. Find it under your profile.' : 'Removed from saved.') },
                    )
                  }
                >
                  <Icon name="heart" size={20} strokeWidth={2} filled={on} />
                </button>
                <button className="opp-card-body" onClick={() => s.openOpp(o.id)} aria-label={`${o.name}, scores ${o.score_shown} of 10: open`}>
                  <span className={`tag${i % 2 ? ' peach' : ''}`}>{o.tag}</span>
                  <h3 className="opp-card-title">{o.name}</h3>
                  <p className="opp-card-text">{o.card}</p>
                </button>
                <Ring value={o.score_shown} size={112} shadow className="opp-ring" label={`Score ${o.score_shown} of 10`} />
              </div>
            );
          })}
        </Carousel>
      )}
    </section>
  );
}

// ---------------------------------------------------------------------- Trending for you

function TrendSection() {
  const q = useTrends();
  const [open, setOpen] = useState<{ t: S['TrendCard']; i: number } | null>(null);
  const title = 'Trending for you';
  const bold = 'for you';
  if (q.isLoading) {
    return (
      <section aria-label={title}>
        <SectionTitle title={title} bold={bold} />
        <div className="skeleton" />
      </section>
    );
  }
  if (q.error) return <SectionError title={title} bold={bold} onRetry={() => q.refetch()} />;
  const cards = q.data ?? [];
  return (
    <section aria-label={title}>
      <SectionTitle title={title} bold={bold} aside={cards.length ? <span className="hint">{cards.length} picking up</span> : undefined} />
      {cards.length === 0 ? (
        <div className="card">
          <p className="muted">Nothing new is picking up in your niche today. Check back tomorrow.</p>
        </div>
      ) : (
        <Carousel label={title} className="trend-carousel">
          {cards.map((t, i) => (
            <button key={t.id} className={`trend-card tone-${toneAt(i + 1)}`} onClick={() => setOpen({ t, i })}>
              <span className="row between">
                <span className={`tag${i % 2 ? '' : ' peach'}`}>
                  <Icon name="trend" size={14} strokeWidth={2} /> {saturation(t.saturation)}
                </span>
                {t.window_end ? <span className="trend-until">until {fmtDate(t.window_end)}</span> : null}
              </span>
              <h3 className="trend-title">{t.name}</h3>
              <p className="trend-why">{t.why_rising}</p>
              <span className="row between" style={{ marginTop: 'auto' }}>
                <span className="trend-angles">{(t.example_angles ?? []).length} ways to make it</span>
                <Arrow />
              </span>
            </button>
          ))}
        </Carousel>
      )}
      {open ? <TrendSheet t={open.t} onClose={() => setOpen(null)} /> : null}
    </section>
  );
}

const saturation = (x: string) => (x === 'unknown' ? 'New' : `${x[0].toUpperCase()}${x.slice(1)} competition`);

function TrendSheet({ t, onClose }: { t: S['TrendCard']; onClose: () => void }) {
  const start = useStartProject();
  return (
    <Overlay labelledBy="trend-title" onClose={onClose}>
      <div className="row between" style={{ marginBottom: 12 }}>
        <span className="tag">
          <Icon name="trend" size={14} strokeWidth={2} /> {saturation(t.saturation)}
        </span>
        <button className="circle" onClick={onClose} aria-label="Close">
          <Icon name="close" size={18} />
        </button>
      </div>
      <h2 id="trend-title" className="sheet-title">
        {t.name}
      </h2>
      <p className="muted" style={{ margin: '0 0 16px' }}>
        {t.summary}
      </p>
      {t.window_start || t.window_end ? (
        <p className="sheet-when">
          <Icon name="clock" size={15} strokeWidth={2} /> {t.window_start ? fmtDate(t.window_start) : 'Now'} – {t.window_end ? fmtDate(t.window_end) : 'ongoing'}
        </p>
      ) : null}
      <div className="card fact-card">
        <div className="fact">
          <span className="fact-sign" aria-hidden="true">
            <Icon name="bolt" size={16} strokeWidth={2} />
          </span>
          <p>{t.why_rising}</p>
        </div>
        <div className="fact">
          <span className="fact-sign" aria-hidden="true">
            <Icon name="check" size={16} strokeWidth={2.4} />
          </span>
          <p>{t.why_it_fits}</p>
        </div>
      </div>
      <SectionTitle title="Make this my way" bold="my way" small />
      <div className="rows">
        {(t.example_angles ?? []).map((a) => (
          <button key={a} className="list-row" disabled={start.isPending} onClick={() => start.mutate(`${a} (trend: ${t.name})`)}>
            <span className="grow">
              <strong>{a}</strong>
            </span>
            <Arrow />
          </button>
        ))}
      </div>
      {(t.hashtags ?? []).length ? (
        <div className="row wrap" style={{ gap: 6, marginTop: 16 }}>
          {(t.hashtags ?? []).slice(0, 5).map((h) => (
            <span key={h} className="tag white">
              #{h}
            </span>
          ))}
        </div>
      ) : null}
    </Overlay>
  );
}

export function fmtDate(iso: string) {
  return new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
}
