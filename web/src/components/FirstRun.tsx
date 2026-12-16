'use client';
/** First-run pieces (v2.1): the live progress strip and the onboarding illustrations. */
import { Icon } from './Icon';
import type { S } from '@/lib/api';

/** What the backend is doing right now, from the onboarding job and the recap. */
export function progressText(st: S['OnboardingStatus'] | undefined): { text: string; done: boolean } {
  if (!st || st.status === 'not_started') return { text: 'Getting started…', done: false };
  if (st.status === 'failed') return { text: st.error || 'Something went wrong reading that account.', done: true };
  if (st.step === 'recap_ready' || st.recap_status === 'ready') return { text: 'Your recap is ready ✓', done: true };
  if (st.step === 'recap' || st.recap_status === 'building') return { text: 'Building your recap…', done: false };
  if (st.step === 'comments' || st.comments_total) {
    return { text: st.reels_found ? `Found ${st.reels_found} reels · reading what your audience says…` : 'Reading what your audience says…', done: false };
  }
  if (st.step === 'reels') return { text: 'Collecting your reels…', done: false };
  return { text: 'Reading your profile…', done: false };
}

export function ProgressStrip({ status }: { status: S['OnboardingStatus'] | undefined }) {
  const p = progressText(status);
  return (
    <div className={`progress-strip${p.done ? ' done' : ''}`} role="status" aria-live="polite">
      <span className="dot" aria-hidden="true" />
      <span>{p.text}</span>
    </div>
  );
}

/** Card 1 and the first screen: an opportunity card with its score ring and heart, as on Home. */
export function ArtHome() {
  const r = 34;
  const c = 2 * Math.PI * r;
  return (
    <svg viewBox="0 0 300 200" width="100%" height="100%" role="img" aria-label="An opportunity area with its score">
      <rect x="40" y="34" width="190" height="146" rx="24" fill="#E5E5F9" />
      <rect x="250" y="50" width="60" height="114" rx="22" fill="#FBE4DC" />
      <rect x="60" y="70" width="44" height="16" rx="8" fill="#D8D7F6" />
      <rect x="60" y="98" width="96" height="12" rx="6" fill="#151C30" />
      <rect x="60" y="116" width="70" height="12" rx="6" fill="#151C30" />
      <rect x="60" y="140" width="110" height="7" rx="3.5" fill="#B9B6EC" />
      <rect x="60" y="153" width="90" height="7" rx="3.5" fill="#B9B6EC" />
      <circle cx="58" cy="36" r="18" fill="#FF7954" />
      <path d="M58 44s-7-4.3-8.6-8.7c-1-3.1 1-5.8 4-5.8 1.9 0 3.1 1 4.6 2.8 1.6-1.8 2.8-2.8 4.7-2.8 3 0 5 2.7 3.9 5.8C65 39.7 58 44 58 44z" fill="#FFFFFF" />
      <circle cx="218" cy="92" r="42" fill="#FFFFFF" />
      <circle cx="218" cy="92" r={r} fill="none" stroke="#EDEDF2" strokeWidth="7" />
      <circle cx="218" cy="92" r={r} fill="none" stroke="#FF7954" strokeWidth="7" strokeLinecap="round" strokeDasharray={c} strokeDashoffset={c * 0.3} transform="rotate(-90 218 92)" />
      <text x="218" y="100" textAnchor="middle" fontSize="22" fontWeight="700" fill="#151C30">
        7/10
      </text>
    </svg>
  );
}

/** Card 2, Idea Studio: an idea turning into a script, a storyboard and a caption. */
export function ArtStudio() {
  const steps = ['Idea', 'Script', 'Storyboard', 'Caption'];
  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 14 }} role="img" aria-label="An idea becoming a script, storyboard and caption">
      <span className="circle violet" style={{ width: 92, height: 92, boxShadow: 'var(--shadow-lift)' }}>
        <Icon name="sparkle" size={42} color="#FFFFFF" />
      </span>
      <div className="chip-row" style={{ justifyContent: 'center', color: 'var(--violet-deep)' }}>
        {steps.map((t) => (
          <span key={t} style={{ background: 'rgba(255,255,255,0.8)', boxShadow: 'var(--shadow-soft)' }}>
            {t}
          </span>
        ))}
      </div>
    </div>
  );
}

/** Card 3, Simulator: a reel playing to a crowd of small AI followers. */
export function ArtSimulator() {
  const dots = [];
  for (let r = 0; r < 4; r++) {
    for (let c = 0; c < 11; c++) {
      const on = (r * 11 + c) % 3 !== 0;
      dots.push(<circle key={`${r}-${c}`} cx={20 + c * 26} cy={136 + r * 16} r={5.5} fill={on ? '#FF7954' : '#D8D7F6'} />);
    }
  }
  return (
    <svg viewBox="0 0 300 200" width="100%" height="100%" role="img" aria-label="A reel watched by AI followers">
      <defs>
        <linearGradient id="reel" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#F0623C" />
          <stop offset="1" stopColor="#FF7954" />
        </linearGradient>
      </defs>
      <rect x="116" y="8" width="68" height="110" rx="16" fill="url(#reel)" />
      <path d="M142 44 v34 l27 -17 z" fill="#FFFFFF" />
      <path d="M204 26 c 20 -6 34 4 36 18 c 2 14 -12 22 -26 20 l -10 10 l 2 -12 c -14 -8 -14 -30 -2 -36z" fill="#FFFFFF" />
      <text x="222" y="50" textAnchor="middle" fontSize="12" fontWeight="600" fill="#151C30">
        why?
      </text>
      {dots}
    </svg>
  );
}
