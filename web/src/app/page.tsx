'use client';
/**
 * The app shell (v4, D248): off-white paper, the sticky "Curo" bar with the profile button (Account,
 * with Saved inside), three tabs (Home, Studio, Simulator) on a white Nav. The dock stacks a fixed
 * hint line and the Composer (where a chat applies) above the Nav.
 */
import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';

import { BackHeader, Loading, Nav, Toast, TopBar } from '@/components/Chrome';
import { Composer } from '@/components/Composer';
import { UpgradeSheet } from '@/components/UpgradeSheet';
import { signedIn } from '@/lib/session';
import { useLatestRecap, useMe, useOpportunity, useSaveOpportunity } from '@/lib/hooks';
import { AccountView } from '@/screens/AccountView';
import { HomeView } from '@/screens/HomeView';
import { OpportunityView } from '@/screens/OpportunityView';
import { SimulatorView } from '@/screens/SimulatorView';
import { StudioView } from '@/screens/StudioView';
import { AppProvider, useApp } from '@/state/app';

export default function Page() {
  const router = useRouter();
  const [ready, setReady] = useState(false);
  useEffect(() => {
    signedIn().then((ok) => (ok ? setReady(true) : router.replace('/start')));
  }, [router]);
  if (!ready) {
    return (
      <div className="app">
        <div className="sheet" style={{ marginTop: 160 }}>
          <Loading />
        </div>
      </div>
    );
  }
  return (
    <AppProvider>
      <Shell />
    </AppProvider>
  );
}

function Shell() {
  const router = useRouter();
  const s = useApp();
  const me = useMe();
  const opp = useOpportunity(s.tab === 'home' ? s.oppId : null);
  const save = useSaveOpportunity();

  useEffect(() => {
    if (me.data && !me.data.onboarded) router.replace(me.data.creator ? '/welcome' : '/start');
  }, [me.data, router]);

  // A new recap opens full screen before Home, once (v2.1 §3.3).
  const latest = useLatestRecap();
  useEffect(() => {
    const r = latest.data;
    if (!r || r.status !== 'ready' || !r.is_new) return;
    const key = `curo.recap.opened.${r.id}`;
    try {
      if (sessionStorage.getItem(key)) return;
      sessionStorage.setItem(key, '1');
    } catch {
      return;
    }
    router.push(`/recap?id=${r.id}`);
  }, [latest.data, router]);

  const saved = save.isPending ? !!save.variables?.save : !!opp.data?.saved;
  const toggleSave = () =>
    opp.data &&
    save.mutate(
      { id: opp.data.id, save: !opp.data.saved },
      { onSuccess: (_d, v) => s.showToast(v.save ? 'Saved. Find it under your profile.' : 'Removed from saved.') },
    );

  let header: React.ReactNode;
  if (s.account) {
    header = <BackHeader title="Your account" onBack={() => s.setAccount(false)} />;
  } else if (s.tab === 'home' && s.oppId) {
    header = <BackHeader title="Opportunity area" onBack={() => s.openOpp(null)} bookmark={{ saved, onToggle: toggleSave }} />;
  } else {
    header = <TopBar profile={{ badge: me.data?.saved_count ?? 0, onOpen: () => s.setAccount(true) }} />;
  }

  let view: React.ReactNode;
  if (s.account) view = <AccountView />;
  else if (s.tab === 'home') view = s.oppId ? <OpportunityView id={s.oppId} saved={saved} onToggleSave={toggleSave} /> : <HomeView />;
  else if (s.tab === 'studio') view = <StudioView />;
  else view = <SimulatorView />;

  const composer = s.account || s.tab === 'home' ? null : s.composer;
  return (
    <div className="app" data-tab={s.account ? 'account' : s.tab}>
      {header}
      <main className="sheet" style={{ paddingBottom: composer ? (composer.hint ? 230 : 200) : 130 }}>
        {view}
      </main>
      <div className="dock">
        <div className="dock-inner">
          {composer?.hint ? <p className="dock-hint">{composer.hint}</p> : null}
          {composer ? (
            <Composer
              placeholder={composer.placeholder}
              busy={composer.busy}
              onSend={composer.onSend}
              onNotice={s.showToast}
              onTyping={s.setTyping}
            />
          ) : null}
          <Nav active={s.account ? null : s.tab} onNav={s.nav} />
        </div>
      </div>
      {s.toast ? <Toast key={s.toast.id} text={s.toast.text} /> : null}
      {s.limit ? <UpgradeSheet limit={s.limit} onClose={s.clearLimit} /> : null}
    </div>
  );
}
