'use client';
/**
 * The shell's chrome (v4, "soft editorial", D248): the sticky top bar ("Curo" in Playfair with the
 * profile button), the back header, the white Nav with three tabs (the open one a coral square),
 * the score ring, the coral-dot section title, the toast and the loading and error states.
 */
import { Icon, type IconName } from './Icon';
import type { Tab } from '@/state/app';

/** "Curo": "Cu" regular and "ro" bold, in Playfair Display. */
export function Wordmark() {
  return (
    <span className="brandmark" role="img" aria-label="Curo">
      Cu<b>ro</b>
    </span>
  );
}

/** The top bar on the three tabs: the wordmark and the profile button, always in view. */
export function TopBar({ profile }: { profile?: { badge: number; onOpen: () => void } | null }) {
  return (
    <header className="topbar">
      <Wordmark />
      {profile ? (
        <button className="icon-btn" onClick={profile.onOpen} aria-label={`Your account and saved${profile.badge ? `, ${profile.badge} saved` : ''}`}>
          <ProfileGlyph />
          {profile.badge > 0 ? (
            <span className="badge" key={profile.badge}>
              {profile.badge}
            </span>
          ) : null}
        </button>
      ) : null}
    </header>
  );
}

/** The outlined person in a circle, as in the design. */
function ProfileGlyph() {
  return (
    <svg width={36} height={36} viewBox="0 0 36 36" aria-hidden="true" focusable="false">
      <circle cx={18} cy={18} r={16.5} fill="none" stroke="currentColor" strokeWidth={1.6} />
      <circle cx={18} cy={14.5} r={5} fill="none" stroke="currentColor" strokeWidth={1.6} />
      <path d="M8.6 28.6c1.8-4.2 5.2-6.3 9.4-6.3s7.6 2.1 9.4 6.3" fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" />
    </svg>
  );
}

/** Kept for the standalone pages (settings, recaps): the wordmark row. */
export function BrandHeader() {
  return <TopBar />;
}

export function BackHeader({
  title,
  onBack,
  bookmark,
}: {
  title: string;
  onBack: () => void;
  sub?: string | null;
  bookmark?: { saved: boolean; onToggle: () => void };
}) {
  return (
    <header className="back-header">
      <button className="circle" onClick={onBack} aria-label="Back">
        <Icon name="back" size={20} strokeWidth={2} />
      </button>
      <span className="back-title">{title}</span>
      {bookmark ? (
        <button
          className={`circle${bookmark.saved ? ' on' : ''}`}
          onClick={bookmark.onToggle}
          aria-pressed={bookmark.saved}
          aria-label={bookmark.saved ? 'Remove from saved' : 'Save for later'}
        >
          <Icon name="bookmark" size={18} strokeWidth={2} filled={bookmark.saved} />
        </button>
      ) : (
        <span style={{ width: 44 }} />
      )}
    </header>
  );
}

const TABS: { id: Tab; label: string; icon: IconName }[] = [
  { id: 'home', label: 'Home', icon: 'home' },
  { id: 'studio', label: 'Studio', icon: 'studio' },
  { id: 'sim', label: 'Simulator', icon: 'simulator' },
];

/** The Nav: a white pill; the open tab's icon sits on a coral square and its label turns coral. */
export function Nav({ active, onNav }: { active: Tab | null; onNav: (t: Tab) => void }) {
  return (
    <nav className="nav" aria-label="Main" role="tablist">
      {TABS.map((t) => {
        const on = t.id === active;
        return (
          <button key={t.id} role="tab" aria-selected={on} aria-label={t.label} className={`nav-item nav-${t.id}${on ? ' on' : ''}`} onClick={() => onNav(t.id)}>
            <span className="nav-icon">
              <Icon name={t.icon} size={22} strokeWidth={1.8} />
            </span>
            <span className="nav-label">{t.label}</span>
          </button>
        );
      })}
    </nav>
  );
}

/**
 * The score ring: a white disc, a light-grey track and a coral arc for the share of the maximum,
 * with the number in the middle ("7/10").
 */
export function Ring({
  value,
  max = 10,
  size = 112,
  stroke,
  label,
  shadow = false,
  className = '',
}: {
  value: number | null | undefined;
  max?: number;
  size?: number;
  stroke?: number;
  label?: string;
  shadow?: boolean;
  className?: string;
}) {
  const w = stroke ?? Math.max(6, Math.round(size * 0.085));
  const r = (size - w) / 2;
  const c = 2 * Math.PI * r;
  const v = value === null || value === undefined ? 0 : Math.max(0, Math.min(max, value));
  const shown = value === null || value === undefined ? '—' : Math.round(value);
  return (
    <span
      className={`ring${shadow ? ' shadow' : ''} ${className}`}
      style={{ width: size, height: size }}
      role="img"
      aria-label={label ?? `Score ${shown} of ${max}`}
    >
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
          strokeDashoffset={c * (1 - v / max)}
          transform={`rotate(-90 ${size / 2} ${size / 2})`}
        />
      </svg>
      <span className="ring-num" style={{ fontSize: Math.round(size * (size >= 64 ? 0.27 : 0.36)) }} aria-hidden="true">
        {shown}
        {size >= 64 ? <small>/{max}</small> : null}
      </span>
    </span>
  );
}

/**
 * A section title as in the design: a coral dot, then the words in Playfair with the last word
 * (or `bold`) in bold. The heading's text stays the plain title.
 */
export function SectionTitle({
  title,
  bold,
  level = 2,
  small = false,
  aside,
  id,
}: {
  title: string;
  bold?: string;
  level?: 1 | 2;
  small?: boolean;
  aside?: React.ReactNode;
  id?: string;
}) {
  const b = bold ?? title.split(' ').slice(-1)[0];
  const lead = title.endsWith(b) ? title.slice(0, title.length - b.length) : `${title} `;
  const Tag = level === 1 ? 'h1' : 'h2';
  return (
    <div className="row between section-row">
      <Tag className={`section-h${small ? ' small' : ''}`} id={id}>
        <span>
          {lead}
          <b>{title.endsWith(b) ? b : ''}</b>
        </span>
      </Tag>
      {aside}
    </div>
  );
}

export function Toast({ text }: { text: string }) {
  return (
    <div className="toast" role="status" aria-live="polite">
      {text}
    </div>
  );
}

export function Loading({ text = 'Loading…' }: { text?: string }) {
  return (
    <div className="loading" role="status">
      <span className="spinner" aria-hidden="true" />
      <span>{text}</span>
    </div>
  );
}

export function ErrorNote({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const msg = error instanceof Error ? error.message : 'Something went wrong.';
  return (
    <div className="card peach" role="alert">
      <p>{msg}</p>
      {onRetry ? (
        <button className="btn small" style={{ marginTop: 12 }} onClick={onRetry}>
          Try again
        </button>
      ) : null}
    </div>
  );
}

/** The arrow in a white rounded square, at the end of a card. */
export function Arrow({ icon = 'arrowRight' }: { icon?: IconName; dark?: boolean }) {
  return (
    <span className="arrow-btn" aria-hidden="true">
      <Icon name={icon} size={20} strokeWidth={1.8} />
    </span>
  );
}

/** A small tag on a card: "Trend", "0:04". */
export function Chip({ children, tone }: { children: React.ReactNode; tone?: 'white' | 'peach' | 'coral' | 'clear' | 'ink' }) {
  return <span className={`tag${tone && tone !== 'clear' && tone !== 'ink' ? ` ${tone}` : ''}`}>{children}</span>;
}
