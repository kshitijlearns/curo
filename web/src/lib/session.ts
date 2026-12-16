/**
 * Sign-in: an email one-time code, or the link in the same mail (either one works).
 *
 * With NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY set, Supabase Auth sends the
 * code and keeps the session (supabase-js). Without them, the backend's local stub does the
 * same in development (POST /v1/auth/otp → /v1/auth/verify; the code is shown on screen).
 * Either way the API receives a bearer token it verifies itself. Never an Instagram login.
 */
import type { SupabaseClient } from '@supabase/supabase-js';

import { DEMO } from './demo';

const KEY = 'curo.session';
const SUPABASE_URL = process.env.NEXT_PUBLIC_SUPABASE_URL || '';
const SUPABASE_ANON = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY || '';

export const usesSupabase = !DEMO && Boolean(SUPABASE_URL && SUPABASE_ANON);

let client: SupabaseClient | null = null;
async function supabase(): Promise<SupabaseClient> {
  if (!client) {
    const { createClient } = await import('@supabase/supabase-js');
    client = createClient(SUPABASE_URL, SUPABASE_ANON, {
      auth: { persistSession: true, autoRefreshToken: true },
    });
  }
  return client;
}

type Local = { token: string; email: string | null; expires: number };

function readLocal(): Local | null {
  if (typeof window === 'undefined') return null;
  try {
    const raw = window.localStorage.getItem(KEY);
    if (!raw) return null;
    const s = JSON.parse(raw) as Local;
    return s.expires > Date.now() ? s : null;
  } catch {
    return null;
  }
}

export async function getToken(): Promise<string | null> {
  if (usesSupabase) {
    const { data } = await (await supabase()).auth.getSession();
    return data.session?.access_token ?? null;
  }
  return readLocal()?.token ?? null;
}

export async function signedIn(): Promise<boolean> {
  return Boolean(await getToken());
}

/**
 * Where a link in Supabase's sign-in mail returns to: the home page of the site the person
 * signed up on, so a preview or production deploy never sends them to localhost. Supabase
 * only honours it when the address is in the project's Redirect URLs list.
 */
export function emailRedirect(origin: string | undefined): string | undefined {
  if (!origin || !/^https?:\/\//.test(origin)) return undefined;
  return `${origin.replace(/\/+$/, '')}/`;
}

/** True for a session that belongs to a saved account (it has an email), not a guest. */
export function isEmailUser(user: { email?: string | null; is_anonymous?: boolean } | null | undefined): boolean {
  return Boolean(user && user.email && !user.is_anonymous);
}

/** Signed in with an email already, for example after tapping the link in the sign-in mail. */
export async function signedInWithEmail(): Promise<boolean> {
  if (usesSupabase) {
    const { data } = await (await supabase()).auth.getSession();
    return isEmailUser(data.session?.user);
  }
  return Boolean(readLocal()?.email);
}

/**
 * Calls back once a saved account signs in on this device, also when the link in the mail is
 * tapped in another tab (supabase-js shares the session between tabs). Returns an unsubscribe.
 */
export async function onEmailSignIn(callback: () => void): Promise<() => void> {
  if (!usesSupabase) return () => {};
  const { data } = (await supabase()).auth.onAuthStateChange((event, session) => {
    if ((event === 'SIGNED_IN' || event === 'TOKEN_REFRESHED') && isEmailUser(session?.user)) callback();
  });
  return () => data.subscription.unsubscribe();
}

/** A plain reason for a failed send, so a mail limit doesn't read as a broken app. */
export function sendCodeError(message: string): string {
  if (/rate limit|too many/i.test(message)) {
    return 'Too many sign-in emails went out in the last hour. Wait about an hour, then send the code again.';
  }
  return message;
}

/** Send the code. Returns the code itself only from the local development stub. */
export async function sendCode(email: string): Promise<string | null> {
  if (usesSupabase) {
    const { error } = await (await supabase()).auth.signInWithOtp({
      email,
      options: {
        shouldCreateUser: true,
        emailRedirectTo: emailRedirect(typeof window === 'undefined' ? undefined : window.location.origin),
      },
    });
    if (error) throw new Error(sendCodeError(error.message));
    return null;
  }
  if (DEMO) return '123456'; // the demo signs anyone in as the demo creator
  const res = await fetch('/api/v1/auth/otp', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email }),
  });
  if (!res.ok) throw new Error('Couldn’t send the code. Check the email address.');
  return (await res.json()).dev_code ?? null;
}

export async function verifyCode(email: string, code: string): Promise<void> {
  if (usesSupabase) {
    const { error } = await (await supabase()).auth.verifyOtp({ email, token: code, type: 'email' });
    if (error) throw new Error('That code didn’t work. Check it, or send a new one.');
    return;
  }
  if (DEMO) {
    window.localStorage.setItem(KEY, JSON.stringify({ token: 'demo', email, expires: Date.now() + 86_400_000 }));
    return;
  }
  const res = await fetch('/api/v1/auth/verify', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, code }),
  });
  if (!res.ok) throw new Error('That code didn’t work. Check it, or send a new one.');
  const s = await res.json();
  window.localStorage.setItem(
    KEY,
    JSON.stringify({ token: s.access_token, email: s.email, expires: Date.now() + s.expires_in * 1000 }),
  );
}

export async function signOut(): Promise<void> {
  if (usesSupabase) await (await supabase()).auth.signOut();
  if (typeof window !== 'undefined') window.localStorage.removeItem(KEY);
}

// ---------------------------------------------------------------- v2.1 first run

function storeLocal(s: { access_token: string; email: string | null; expires_in: number }) {
  window.localStorage.setItem(
    KEY,
    JSON.stringify({ token: s.access_token, email: s.email, expires: Date.now() + s.expires_in * 1000 }),
  );
}

/** A session before any email: Supabase anonymous sign-in, or the local stub. */
export async function startAnonymous(): Promise<void> {
  if (await getToken()) return;
  if (usesSupabase) {
    const { error } = await (await supabase()).auth.signInAnonymously();
    if (error) throw new Error('Couldn’t start a session. Try again.');
    return;
  }
  if (DEMO) {
    window.localStorage.setItem(KEY, JSON.stringify({ token: 'demo', email: null, expires: Date.now() + 86_400_000 }));
    return;
  }
  const res = await fetch('/api/v1/auth/anonymous', { method: 'POST' });
  if (!res.ok) throw new Error('Couldn’t start a session. Try again.');
  storeLocal(await res.json());
}

/** Step 5, part 1: email a code to save this account. Returns the code in development. */
export async function sendSaveCode(email: string): Promise<string | null> {
  if (usesSupabase) {
    const { error } = await (await supabase()).auth.updateUser(
      { email },
      { emailRedirectTo: emailRedirect(typeof window === 'undefined' ? undefined : window.location.origin) },
    );
    if (error) throw new Error(error.message);
    return null;
  }
  return sendCode(email);
}

/** Step 5, part 2: verify the code and turn the anonymous session into this account. */
export async function saveAccount(email: string, code: string): Promise<void> {
  if (usesSupabase) {
    const { error } = await (await supabase()).auth.verifyOtp({ email, token: code, type: 'email_change' });
    if (error) throw new Error('That code didn’t work. Check it, or send a new one.');
    return;
  }
  if (DEMO) {
    window.localStorage.setItem(KEY, JSON.stringify({ token: 'demo', email, expires: Date.now() + 86_400_000 }));
    window.sessionStorage.setItem('curo.demo.saved', '1');
    return;
  }
  const token = await getToken();
  const res = await fetch('/api/v1/auth/convert', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify({ email, code }),
  });
  if (res.status === 409) {
    throw new Error('That email already has a CURO account. Sign in with it instead.');
  }
  if (!res.ok) throw new Error('That code didn’t work. Check it, or send a new one.');
  storeLocal(await res.json());
}

/** Set when the creator chose "Maybe later" on Save your account (Home reminds them next visit). */
export const LATER_KEY = 'curo.save.later';
