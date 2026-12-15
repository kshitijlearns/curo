import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AppProvider } from '@/state/app';

vi.mock('next/navigation', () => ({ useRouter: () => ({ push() {}, replace() {} }) }));
vi.mock('next/link', () => ({ default: ({ href, children, ...rest }: any) => <a href={href} {...rest}>{children}</a> }));

vi.mock('@/lib/hooks', () => ({
  useMe: () => ({ data: { account: { username: 'curo.demo' }, is_anonymous: false } }),
  useLatestRecap: () => ({ isLoading: false, isSuccess: true, data: null }),
  useOnboardingStatus: () => ({ data: undefined }),
  useOpportunities: () => ({ isLoading: false, data: [] }),
  useTrends: () => ({ isLoading: false, data: [] }),
  useSaveOpportunity: () => ({ isPending: false, mutate() {} }),
}));

import { HomeView } from './HomeView';

function mount() {
  vi.stubGlobal('matchMedia', (q: string) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {} }));
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <AppProvider>
        <HomeView />
      </AppProvider>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe('Home', () => {
  it('shows the v4 sections in order, opportunity areas first', () => {
    mount();
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('Opportunity Area');
    const titles = screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent);
    expect(titles).toEqual(['Trending for you', 'Your Creator Recap']);
  });

  it('has no follower personas (D251)', () => {
    mount();
    expect(screen.queryByText(/Your followers|They want more of|Personas are summaries/)).toBeNull();
  });
});
