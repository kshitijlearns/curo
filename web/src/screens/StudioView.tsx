'use client';
/**
 * Studio (v4, "soft editorial", D248). Opened from the Nav it reads like a chat: type any idea and
 * Curo scores it with your followers, then "Make this". A project goes through four steps on a
 * stepper (the open one a coral pill with its name, the others numbered circles):
 * 1. Ideas: lavender cards, each with its score ring over the card's edge and an arrow to pick it
 * 2. Script: what the draft runs to, then each beat: its time in coral, what it does in italics,
 *    and the line in a lavender box (with a highlight where Curo expects it to drive comments,
 *    likes or shares)
 * 3. Storyboard: a row of line-drawn frames; the one in front shows its time, shot and what to do
 * 4. Caption: pick one, choose up to five hashtags, save the draft
 * On steps 2–4 a fixed line above the Composer says what it's for; Ask Curo changes the step in
 * plain words. A project credit includes up to 10 revisions.
 */
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useState } from 'react';

import { AskThread, useAskCuro } from '@/components/AskCuro';
import { Carousel } from '@/components/Carousel';
import { Arrow, ErrorNote, Loading, Ring, SectionTitle } from '@/components/Chrome';
import { Icon } from '@/components/Icon';
import { WhoThisIsFor } from '@/components/Personas';
import { api, waitForJob, type S } from '@/lib/api';
import { useOpportunities, usePersonaReactions, useProject, useSaved } from '@/lib/hooks';
import { useApp } from '@/state/app';

const MAX_HASHTAGS = 5;
type Step = 'ideas' | 'script' | 'storyboard' | 'caption';
const STEPS: { id: Step; label: string }[] = [
  { id: 'ideas', label: 'Ideas' },
  { id: 'script', label: 'Script' },
  { id: 'storyboard', label: 'Storyboard' },
  { id: 'caption', label: 'Caption' },
];

/** The line above the Composer on each step (none on Ideas: you pick one there). */
const HINT: Record<Step, string | undefined> = {
  ideas: undefined,
  script: 'Dump your script idea here if you have something on your mind.',
  storyboard: 'Tell Curo what to change in a shot, in your own words.',
  caption: 'Dump your caption idea if you have anything on your mind.',
};

export function StudioView() {
  const s = useApp();
  return s.projectId ? <ProjectView id={s.projectId} /> : <StudioStart />;
}

/** The page title, as in the design. */
function StudioTitle() {
  return <h1 className="page-title">Studio</h1>;
}

// ---------------------------------------------------------------------- start: a chat

type Check = { idea: string; v: S['Validation'] | null; error?: string };

function StudioStart() {
  const s = useApp();
  const saved = useSaved();
  const opps = useOpportunities();
  const qc = useQueryClient();
  const [checks, setChecks] = useState<Check[]>([]);
  const check = useMutation({
    mutationFn: (text: string) => api<S['Validation']>('/ideas/validate', { body: { text } }),
    onMutate: (text) => setChecks((c) => [...c, { idea: text, v: null }]),
    onSuccess: (v, text) => setChecks((c) => c.map((x, i) => (i === c.length - 1 && x.idea === text ? { ...x, v } : x))),
    onError: (e, text) =>
      setChecks((c) => c.map((x, i) => (i === c.length - 1 && x.idea === text ? { ...x, error: e instanceof Error ? e.message : 'Curo couldn’t score that.' } : x))),
  });
  const make = useMutation({
    mutationFn: (text: string) => api<S['ProjectStarted']>('/projects', { body: { idea_text: text } }),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ['me'] });
      s.openProject(r.project_id);
    },
  });

  useEffect(() => {
    s.setComposer({
      placeholder: 'Type an idea to check it',
      busy: check.isPending,
      onSend: (t) => check.mutate(t),
    });
    return () => s.setComposer(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [check.isPending]);

  useEffect(() => {
    if (checks.length) window.scrollTo({ top: document.body.scrollHeight, behavior: 'smooth' });
  }, [checks]);

  const drafts = saved.data?.drafts ?? [];
  return (
    <>
      <StudioTitle />
      {checks.length === 0 ? (
        <div className="chat-empty">
          <span className="chat-empty-mark" aria-hidden="true">
            <Icon name="studio" size={26} strokeWidth={1.8} />
          </span>
          <p className="chat-empty-title">
            What’s on your <b>mind?</b>
          </p>
          <p className="chat-empty-text">Type any idea or thought you have below to validate it with Curo.</p>
        </div>
      ) : (
        <div className="chat" aria-live="polite">
          {checks.map((c, i) => (
            <div key={i} className="chat-turn">
              <div className="bubble me">{c.idea}</div>
              {c.error ? (
                <div className="bubble them">{c.error}</div>
              ) : !c.v ? (
                <div className="bubble them typing" role="status" aria-label="Scoring your idea">
                  <i />
                  <i />
                  <i />
                </div>
              ) : (
                <section className="verdict" aria-label="Your idea’s score">
                  <Ring value={Math.round(c.v.score * 10)} size={96} shadow className="verdict-ring" label={`Score ${Math.round(c.v.score * 10)} of 10`} />
                  <span className="tag">{c.v.verdict}</span>
                  <h3 className="verdict-title">{c.idea}</h3>
                  {c.v.personas?.summary ? <p className="verdict-sum">{c.v.personas.summary}</p> : null}
                  <ul className="verdict-list">
                    {c.v.reasons.map((r) => (
                      <li key={r.text}>
                        <strong>{r.text}</strong>
                        <small>{r.evidence}</small>
                      </li>
                    ))}
                    {c.v.tweaks.map((t) => (
                      <li key={t.text} className="tweak">
                        <strong>{t.text}</strong>
                      </li>
                    ))}
                  </ul>
                  <button className="btn block" onClick={() => make.mutate(c.idea)} disabled={make.isPending}>
                    {make.isPending ? 'Starting…' : 'Make this'} <Icon name="arrowRight" size={18} strokeWidth={2} />
                  </button>
                </section>
              )}
            </div>
          ))}
        </div>
      )}

      {opps.data?.length ? (
        <section aria-label="Start from an opportunity">
          <SectionTitle title="Start from an opportunity" bold="opportunity" small />
          <div className="rows">
            {opps.data.slice(0, 3).map((o) => (
              <button
                key={o.id}
                className="list-row"
                onClick={() => {
                  s.nav('home');
                  s.openOpp(o.id);
                }}
              >
                <Ring value={o.score_shown} size={48} stroke={5} />
                <span className="grow">
                  <strong>{o.name}</strong>
                  <small>{o.tag}</small>
                </span>
                <Arrow />
              </button>
            ))}
          </div>
        </section>
      ) : null}

      {drafts.length ? (
        <section aria-label="Your drafts">
          <SectionTitle title="Your drafts" small />
          <div className="rows">
            {drafts.map((d) => (
              <button key={d.id} className="list-row" onClick={() => s.openProject(d.id)}>
                <span className="dot" aria-hidden="true" />
                <span className="grow">
                  <strong>{d.title}</strong>
                  {d.opportunity ? <small>{d.opportunity}</small> : null}
                </span>
                <Icon name="chevronRight" size={18} strokeWidth={2} />
              </button>
            ))}
          </div>
        </section>
      ) : null}
    </>
  );
}

// ---------------------------------------------------------------------- a project

function ProjectView({ id }: { id: string }) {
  const s = useApp();
  const qc = useQueryClient();
  const q = useProject(id);
  const [step, setStep] = useState<Step | null>(null);
  const [running, setRunning] = useState<string | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ['project', id] });

  const p = q.data;
  const current: Step = step ?? stepOf(p);
  const ask = useAskCuro({ screen: screenOf(current), projectId: id, onJobDone: refresh });

  useEffect(() => {
    if (current === 'ideas') {
      s.setComposer(null);
      return;
    }
    s.setComposer({
      placeholder: `Change the ${current} in your words`,
      hint: HINT[current],
      busy: ask.busy || !!running,
      onSend: (t) => ask.send(t),
    });
    return () => s.setComposer(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [current, ask.busy, running, ask.send]);

  /** Start a step's job and wait for it. */
  const run = async (label: string, path: string, body: unknown = {}) => {
    setRunning(label);
    try {
      const job = await api<S['StudioJob']>(`/projects/${id}/${path}`, { body });
      await waitForJob(job.job_id);
      await refresh();
    } catch (e) {
      s.showToast(e instanceof Error ? e.message : 'That didn’t work.');
    } finally {
      setRunning(null);
    }
  };

  const saveDraft = async () => {
    await api(`/projects/${id}/save`, { body: { step: current } });
    qc.invalidateQueries({ queryKey: ['saved'] });
    qc.invalidateQueries({ queryKey: ['me'] });
    s.showToast('Draft saved. Find it under your profile.');
  };

  if (q.isLoading) return <Loading />;
  if (q.error || !p) return <ErrorNote error={q.error} onRetry={() => q.refetch()} />;

  const idx = STEPS.findIndex((x) => x.id === current);
  return (
    <>
      <div className="row between project-top">
        <button className="text-btn" onClick={() => s.openProject(null)}>
          <Icon name="back" size={16} strokeWidth={2} /> New idea
        </button>
        <button className="text-btn" onClick={saveDraft}>
          <Icon name="bookmark" size={16} strokeWidth={2} /> Save draft
        </button>
      </div>
      <StudioTitle />
      <p className="project-name">
        <i className="dot" aria-hidden="true" />
        {p.opportunity?.name || p.title || 'Your idea'}
      </p>

      <nav className="stepper" aria-label="Studio steps">
        {STEPS.map((st, i) => {
          const on = st.id === current;
          return (
            <span key={st.id} className="stepper-item">
              {i > 0 ? <i className={`stepper-line${i <= idx ? ' done' : ''}`} aria-hidden="true" /> : null}
              <button
                aria-current={on ? 'step' : undefined}
                aria-label={`Step ${i + 1}: ${st.label}`}
                className={`step${on ? ' on' : i < idx ? ' done' : ''}`}
                onClick={() => setStep(st.id)}
                disabled={!reachable(p, st.id)}
              >
                {on ? st.label : i + 1}
              </button>
            </span>
          );
        })}
      </nav>

      {running ? <Working text={running} /> : null}

      {current === 'ideas' ? (
        <IdeasStep
          p={p}
          busy={!!running}
          onMore={() => run('Writing three new ideas…', 'ideas', { prompt: null })}
          onPick={async (ideaId) => {
            await api(`/projects/${id}/ideas/${ideaId}/select`, { body: {} });
            setStep('script');
            if (!p.script) await run('Writing your script…', 'script', { direction: null, regenerate: false });
            else refresh();
          }}
        />
      ) : null}
      {current === 'script' ? (
        <ScriptStep
          p={p}
          busy={!!running}
          onWrite={() => run('Writing your script…', 'script', { direction: null, regenerate: !!p.script })}
          onOwn={async (text) => {
            await api(`/projects/${id}/script`, { method: 'PUT', body: { text } });
            refresh();
          }}
          onNext={async () => {
            setStep('storyboard');
            if (!p.storyboard || !p.storyboard.up_to_date) await run('Drawing your storyboard…', 'storyboard');
          }}
        />
      ) : null}
      {current === 'storyboard' ? (
        <StoryboardStep
          p={p}
          busy={!!running}
          onDraw={() => run('Drawing your storyboard…', 'storyboard')}
          onNext={async () => {
            setStep('caption');
            if (!p.captions) await run('Writing captions and hashtags…', 'captions');
          }}
        />
      ) : null}
      {current === 'caption' ? (
        <CaptionStep
          p={p}
          busy={!!running}
          onWrite={() => run('Writing captions and hashtags…', 'captions')}
          onChange={refresh}
          onSave={saveDraft}
        />
      ) : null}

      <AskThread messages={ask.messages} busy={ask.busy} />
    </>
  );
}

/** A step running: a soft card with a spinner. */
function Working({ text }: { text: string }) {
  return (
    <div className="working" role="status">
      <span className="spinner" aria-hidden="true" />
      <span>{text}</span>
    </div>
  );
}

function stepOf(p?: S['Project']): Step {
  if (!p) return 'ideas';
  if (p.step === 'caption' || p.step === 'final') return 'caption';
  if (p.step === 'storyboard') return 'storyboard';
  if (p.step === 'script' || p.step === 'idea') return p.script ? 'script' : 'ideas';
  return 'ideas';
}

function reachable(p: S['Project'], st: Step) {
  if (st === 'ideas') return true;
  if (st === 'script') return !!p.idea;
  if (st === 'storyboard') return !!p.script;
  return !!p.storyboard;
}

function screenOf(st: Step): S['ChatIn']['screen'] {
  return st === 'ideas' ? 'studio:ideas' : st === 'caption' ? 'studio:caption' : (`studio:${st}` as S['ChatIn']['screen']);
}

// ---------------------------------------------------------------------- 1. ideas

const SLOT = { proven: 'Proven for you', adapted: 'A trend, made yours', explore: 'Worth exploring' };

function IdeasStep({ p, busy, onMore, onPick }: { p: S['Project']; busy: boolean; onMore: () => void; onPick: (id: string) => void }) {
  const rounds = p.rounds as S['IdeaRound'][];
  const latest = rounds[rounds.length - 1];
  // A project from the creator's own idea (or a persona's "Make this") starts with that idea.
  const shown = latest?.ideas ?? (p.idea ? [p.idea] : []);
  if (!shown.length) return busy ? null : <Working text="Curo is writing your first three ideas…" />;
  return (
    <>
      <div className="ideas">
        {shown.map((idea, i) => {
          const score = idea.score === null || idea.score === undefined ? null : Math.round(idea.score * 10);
          return (
            <article key={idea.id} className={`idea-card${idea.selected ? ' picked' : ''}`} style={{ animationDelay: `${i * 70}ms` }}>
              <Ring value={score} size={104} className="idea-ring" label={score === null ? 'Not scored yet' : `Idea score ${score} of 10`} />
              <div className="idea-main">
                <span className="idea-slot">
                  {idea.selected ? <Icon name="check" size={12} strokeWidth={3} /> : null}
                  {idea.slot ? SLOT[idea.slot] : 'Your idea'}
                </span>
                <h3 className="idea-title">{idea.text}</h3>
                <p className="idea-desc">{idea.description}</p>
              </div>
              <button className="arrow-btn idea-go" onClick={() => onPick(idea.id)} disabled={busy} aria-label={`${idea.selected ? 'Continue with' : 'Make'}: ${idea.text}`}>
                <Icon name="arrowRight" size={20} strokeWidth={1.8} />
              </button>
            </article>
          );
        })}
      </div>
      <button className="btn block ghost" onClick={onMore} disabled={busy}>
        <Icon name="refresh" size={18} strokeWidth={2} /> Three different ideas
      </button>
    </>
  );
}

// ---------------------------------------------------------------------- 2. script

/** What each kind of beat does, in a few words (the line under its time). */
const ROLE_NOTE: Record<string, string> = {
  hook: 'Builds curiosity about what’s coming.',
  setup: 'Sets up the idea in one line.',
  item: 'Shows the next look and keeps people watching.',
  payoff: 'Pays off the hook.',
  ending: 'Closes the reel and asks for a reply.',
  cta: 'Tells people what to do next.',
};

function ScriptStep({
  p,
  busy,
  onWrite,
  onOwn,
  onNext,
}: {
  p: S['Project'];
  busy: boolean;
  onWrite: () => void;
  onOwn: (text: string) => void;
  onNext: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState('');
  const sc = p.script;
  if (!sc) {
    return (
      <button className="btn block" onClick={onWrite} disabled={busy}>
        Write the script <Icon name="arrowRight" size={18} strokeWidth={2} />
      </button>
    );
  }
  const changed = sc.version > 1 ? (sc.changed_beat_ids ?? []) : [];
  return (
    <>
      <p className="script-sum">{sc.reply || `This draft runs about ${Math.round(sc.seconds)} seconds, ${sc.words} words.`}</p>
      {editing ? (
        <>
          <textarea className="field" value={text} onChange={(e) => setText(e.target.value)} aria-label="Your script" rows={10} />
          <div className="row" style={{ marginTop: 12 }}>
            <button className="btn" onClick={() => (onOwn(text), setEditing(false))} disabled={!text.trim()}>
              Use my script
            </button>
            <button className="btn ghost" onClick={() => setEditing(false)}>
              Cancel
            </button>
          </div>
        </>
      ) : (
        <ol className="beats" aria-label="Script beats">
          {sc.beats.map((b) => {
            const note = b.note as { title?: string; desc?: string; text?: string } | null;
            return (
              <li key={b.id} className="beat">
                <p className="beat-meta">
                  <span className="beat-time">{b.t}</span>
                  <span className="beat-sep"> · </span>
                  <em>{ROLE_NOTE[b.role] ?? note?.desc ?? b.role}</em>
                </p>
                <div className="beat-line">
                  <p>{b.text}</p>
                  {note?.title || changed.includes(b.id) ? (
                    <span className="row wrap" style={{ gap: 6, marginTop: 8 }}>
                      {note?.title ? (
                        <mark className="beat-mark" title={note.desc}>
                          {note.title}
                        </mark>
                      ) : null}
                      {changed.includes(b.id) ? <span className="tag white">Changed</span> : null}
                    </span>
                  ) : null}
                </div>
              </li>
            );
          })}
        </ol>
      )}
      {!editing ? (
        <>
          <button className="btn block" onClick={onNext} disabled={busy}>
            Next: storyboard <Icon name="arrowRight" size={18} strokeWidth={2} />
          </button>
          <div className="row" style={{ justifyContent: 'center', gap: 24, marginTop: 14 }}>
            <button className="text-btn" onClick={onWrite} disabled={busy}>
              <Icon name="refresh" size={15} strokeWidth={2} /> Write it again
            </button>
            <button
              className="text-btn"
              onClick={() => {
                setText(sc.beats.map((b) => b.text).join('\n'));
                setEditing(true);
              }}
            >
              <Icon name="lines" size={15} strokeWidth={2} /> My own words
            </button>
          </div>
        </>
      ) : null}
    </>
  );
}

// ---------------------------------------------------------------------- 3. storyboard

function StoryboardStep({ p, busy, onDraw, onNext }: { p: S['Project']; busy: boolean; onDraw: () => void; onNext: () => void }) {
  const sb = p.storyboard;
  const [at, setAt] = useState(0);
  if (!sb) {
    return (
      <button className="btn block" onClick={onDraw} disabled={busy}>
        Draw the storyboard <Icon name="arrowRight" size={18} strokeWidth={2} />
      </button>
    );
  }
  const f = sb.frames[Math.min(at, sb.frames.length - 1)];
  return (
    <>
      {!sb.up_to_date ? (
        <div className="banner" role="note">
          <span className="banner-main">
            <strong>The script changed</strong>
            <small>Redraw to match it.</small>
          </span>
          <button className="btn small" onClick={onDraw} disabled={busy}>
            Redraw
          </button>
        </div>
      ) : null}
      {f ? (
        <div className="row between frame-head">
          <span className="time-pill">{f.t}</span>
          <span className="frame-shot">{f.shot_type.replaceAll('_', ' ').replace(/\s*·\s*/g, '  •  ')}</span>
        </div>
      ) : null}
      <Carousel label="Storyboard frames" className="frames" onPage={setAt}>
        {sb.frames.map((fr, i) => (
          <figure key={fr.id} className="frame" style={{ opacity: fr.stale ? 0.55 : 1 }} aria-label={`Frame ${i + 1}, ${fr.t}: ${fr.instruction}`}>
            <FrameSketch shot={fr.shot_type} seed={i} />
            {fr.onscreen_text ? <figcaption className="frame-text">{fr.onscreen_text}</figcaption> : null}
          </figure>
        ))}
      </Carousel>
      {f ? (
        <div className="frame-words" aria-live="polite">
          <p className="frame-do">{f.instruction}</p>
          <p className="frame-says">
            <Icon name="mic" size={14} strokeWidth={2} /> “{f.line}”
          </p>
          {f.transition ? <p className="frame-cut">Then: {f.transition.toLowerCase()}</p> : null}
        </div>
      ) : null}
      <p className="small muted" style={{ margin: '0 0 16px' }}>
        {sb.feasibility.label} to shoot · {sb.frames.length} frames. {sb.feasibility.detail}
      </p>
      <button className="btn block" onClick={onNext} disabled={busy}>
        Next: caption <Icon name="arrowRight" size={18} strokeWidth={2} />
      </button>
    </>
  );
}

/** A line drawing for a frame, by shot: a close-up of hands and fabric, a face to camera, or a
 *  full-length figure. Navy strokes on white, like a storyboard sketch. */
function FrameSketch({ shot, seed }: { shot: string; seed: number }) {
  const k = shot.toLowerCase();
  const kind = k.includes('close') ? 'close' : k.includes('full') || k.includes('wide') ? 'full' : 'mid';
  const st = { fill: 'none', stroke: 'var(--navy)', strokeWidth: 2, strokeLinecap: 'round', strokeLinejoin: 'round' } as const;
  const thin = { ...st, strokeWidth: 1.3 };
  const flip = seed % 2 ? 'translate(320 0) scale(-1 1)' : undefined;
  return (
    <svg viewBox="0 0 320 210" className="sketch" aria-hidden="true">
      <g transform={flip}>
        {kind === 'close' ? (
          <>
            {/* close on a face in profile, hair falling past it, a hand raising the outfit */}
            <path d="M150 0c-6 30-4 52 4 70" {...thin} />
            <path d="M176 0c-12 26-18 44-16 64 2 14 10 22 10 32 0 6-6 8-6 14 0 4 6 4 6 8s-4 6-2 10c3 5 10 4 12 10 2 8-4 14 2 20 8 8 26 4 38 0" {...st} />
            <path d="M182 120c6 22 8 50 4 90" {...st} />
            <path d="M176 0c30 6 52 26 60 60 6 26 4 60 0 96M200 0c26 14 44 40 50 80 4 32 2 80-2 130M226 0c20 22 34 56 38 100 2 40 0 76-4 110M250 0c14 20 24 50 28 90 4 44 2 84-2 120" {...thin} />
            <path d="M168 58c6-4 14-4 18 0" {...thin} />
            <path d="M172 66c4 2 8 2 12 0" {...thin} />
            <path d="M36 210c10-34 30-62 60-80 18-11 36-14 50-10" {...st} />
            <path d="M96 130c-2-14 6-26 18-30 10-3 20 2 22 10M136 110c6-8 16-8 22-2" {...st} />
            <path d="M60 60c20 16 30 40 34 70M40 74c18 14 26 34 30 58" {...thin} />
          </>
        ) : kind === 'full' ? (
          <>
            {/* a full-length figure on a mark, the tripod's frame */}
            <path d="M20 196h280" {...thin} strokeDasharray="4 6" />
            <circle cx={160} cy={42} r={16} {...st} />
            <path d="M150 34c4-12 18-14 24-4 4 8 0 18-6 22" {...thin} />
            <path d="M160 58v12M138 74c14-6 30-6 44 0l6 50-10 2M138 74l-6 50 10 2" {...st} />
            <path d="M132 124c-6 24-14 46-20 68h96c-6-22-14-44-20-68" {...st} />
            <path d="M126 150c22 6 46 6 68 0M120 172c26 6 54 6 80 0" {...thin} />
            <path d="M60 60v120M60 60l-14 132M60 60l14 132" {...thin} />
            <rect x={50} y={46} width={22} height={14} rx={3} {...thin} />
          </>
        ) : (
          <>
            {/* head and shoulders, talking to camera */}
            <path d="M112 210c4-40 22-62 48-70M208 210c-4-40-22-62-48-70" {...st} />
            <path d="M126 82c0-34 16-54 38-54s38 20 38 54c0 30-16 52-38 52s-38-22-38-52z" {...st} />
            <path d="M126 76c10-2 30-12 40-30 8 16 24 26 38 28" {...st} />
            <path d="M150 86h8M172 86h8M162 96v12h-4M152 116c6 4 14 4 20 0" {...thin} />
            <path d="M120 70c-10 30-8 70 4 100M208 70c10 30 8 70-4 100" {...thin} />
            <path d="M262 40c10 10 10 26 0 36M274 30c16 16 16 40 0 56" {...thin} />
          </>
        )}
      </g>
      <rect x={1} y={1} width={318} height={208} rx={14} fill="none" stroke="var(--navy)" strokeWidth={1.6} />
    </svg>
  );
}

// ---------------------------------------------------------------------- 4. caption

const JOB_ICON = { comments: 'comments', likes: 'likes', shares: 'shares', saves: 'bookmark' } as const;

function CaptionStep({
  p,
  busy,
  onWrite,
  onChange,
  onSave,
}: {
  p: S['Project'];
  busy: boolean;
  onWrite: () => void;
  onChange: () => void;
  onSave: () => void;
}) {
  const s = useApp();
  const c = p.captions;
  const who = usePersonaReactions(p.id, c ? `caption:${c.version}` : null, { target_type: 'caption' });
  const [tags, setTags] = useState<string[]>(c?.hashtags ?? []);
  useEffect(() => setTags(c?.hashtags ?? []), [c?.hashtags]);
  const candidates = useMemo(() => c?.candidates ?? [], [c]);
  if (!c) {
    return (
      <button className="btn block" onClick={onWrite} disabled={busy}>
        Write captions and hashtags <Icon name="arrowRight" size={18} strokeWidth={2} />
      </button>
    );
  }
  const toggle = async (tag: string) => {
    const next = tags.includes(tag) ? tags.filter((t) => t !== tag) : [...tags, tag];
    if (next.length > MAX_HASHTAGS) {
      s.showToast('You can pick five hashtags. Remove one first.');
      return;
    }
    setTags(next);
    try {
      await api(`/projects/${p.id}/hashtags`, { method: 'PUT', body: { hashtags: next } });
      onChange();
    } catch (e) {
      s.showToast(e instanceof Error ? e.message : 'Couldn’t save the hashtags.');
    }
  };
  return (
    <>
      <SectionTitle title="Pick a caption" bold="caption" small />
      <div className="stack">
        {c.options.map((o, i) => {
          const on = c.chosen === i;
          return (
            <button
              key={i}
              className={`caption-card${on ? ' on' : ''}`}
              onClick={async () => {
                await api(`/projects/${p.id}/caption`, { method: 'PUT', body: { chosen: i } });
                onChange();
              }}
              aria-pressed={on}
            >
              <span className="row between">
                <span className="tag">
                  <Icon name={JOB_ICON[o.job as keyof typeof JOB_ICON] ?? 'sparkle'} size={13} strokeWidth={2} /> For {o.job}
                </span>
                <span className={`radio${on ? ' on' : ''}`} aria-hidden="true">
                  {on ? <Icon name="check" size={14} strokeWidth={3} /> : null}
                </span>
              </span>
              <span className="caption-text">{o.text}</span>
              <span className="caption-why">{o.why}</span>
            </button>
          );
        })}
      </div>
      <SectionTitle
        title="Hashtags"
        small
        aside={
          <span className="tag-count" aria-label={`${tags.length} of ${MAX_HASHTAGS} hashtags`}>
            {tags.length}/{MAX_HASHTAGS}
          </span>
        }
      />
      <p className="small muted" style={{ margin: '-8px 0 12px' }}>
        Pick up to five.
      </p>
      <div className="row wrap" style={{ gap: 8, marginBottom: 24 }}>
        {[...new Set([...tags, ...candidates.map((h) => h.tag)])].map((tag) => {
          const on = tags.includes(tag);
          const full = !on && tags.length >= MAX_HASHTAGS;
          const kind = candidates.find((h) => h.tag === tag)?.kind;
          return (
            <button key={tag} className={`hashtag${on ? ' on' : ''}${full ? ' full' : ''}`} aria-pressed={on} onClick={() => toggle(tag)}>
              #{tag}
              {kind && !on ? <small>{kind}</small> : null}
            </button>
          );
        })}
      </div>
      <WhoThisIsFor data={who.data} />
      <button className="btn block" style={{ marginTop: 8 }} onClick={onSave}>
        <Icon name="bookmark" size={18} strokeWidth={2} /> Save draft
      </button>
    </>
  );
}
