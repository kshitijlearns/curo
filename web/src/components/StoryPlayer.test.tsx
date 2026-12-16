import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { S } from '@/lib/api';

import { StoryPlayer } from './StoryPlayer';

const visual = { bg: 'lavender', fg: 'ink', accent: 'blue', milestone: false, seconds: 6 };
const slide = (slide_id: string, facts: Record<string, unknown> = {}, bg = 'lavender') => ({
  slide_id,
  facts: { display: ['x'], how: 'x', ...facts },
  copy: { headline: `Headline ${slide_id}`, subline: 'Sub' },
  visual: { ...visual, bg },
});
const recap = {
  id: 'r1',
  period_label: 'Your story so far',
  period_start: '2027-05-01',
  slides: [
    slide('intro'),
    slide('views_total', { views: 1200 }, 'ink'),
    slide('followers_intro', { personas: [] }),
    slide('persona_1', { name: 'The Friend Tagger', share_pct: 34, color: 'blue', avatar_seed: 1 }),
    slide('followers_summary', { personas: [] }),
    slide('next_up'),
  ],
} as unknown as S['Recap'];

const next = () => fireEvent.keyDown(window, { key: 'ArrowRight' });

beforeEach(() => {
  vi.stubGlobal('matchMedia', (q: string) => ({ matches: q.includes('reduce'), media: q, addEventListener() {}, removeEventListener() {} }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe('the Creator Recap', () => {
  it('skips the old follower-persona slides (D251)', () => {
    render(<StoryPlayer recap={recap} onClose={() => {}} />);
    expect(screen.getByText(/1\/3/)).toBeTruthy();
    next();
    expect(document.querySelector('.story-col')?.getAttribute('data-scene')).toBe('deep');
    next();
    expect(screen.getByText('Headline next_up')).toBeTruthy();
    expect(screen.queryByText(/Personas are summaries/)).toBeNull();
    expect(document.querySelector('svg.pa')).toBeNull();
  });

  it('opens at a slide counted among the slides it shows', () => {
    render(<StoryPlayer recap={recap} start={2} onClose={() => {}} />);
    expect(screen.getByText('Headline next_up')).toBeTruthy();
  });
});
