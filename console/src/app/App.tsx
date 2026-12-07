import { HashRouter, Route, Routes, useLocation } from 'react-router-dom';
import { ThemeProvider } from './theme';
import { ServiceGate } from './ServiceGate';
import { PageMetaProvider, ShellDataProvider } from './shellData';
import { Shell } from './Shell';
import { UiProvider } from '../components/ui';
import { Home } from '../features/home/Home';
import { ModelsList } from '../features/models/ModelsList';
import { ModelDetail } from '../features/models/ModelDetail';
import { ModelFormPage } from '../features/models/ModelForm';
import { Hosts } from '../features/hosts/Hosts';
import { StudiesList } from '../features/studies/StudiesList';
import { StudyBuilder } from '../features/studies/StudyBuilder';
import { RunLauncher } from '../features/runs/RunLauncher';
import { RunMonitor } from '../features/runs/RunMonitor';
import { RunsList } from '../features/runs/RunsList';
import { Results } from '../features/results/Results';
import { Comparisons } from '../features/comparisons/Comparisons';
import { Charts } from '../features/charts/Charts';
import { Inspector } from '../features/inspect/Inspector';
import { Efficiency } from '../features/efficiency/Efficiency';
import { Reports } from '../features/reports/Reports';
import { StudyPicker } from '../features/common/StudyPicker';
import { DesignReference } from '../features/design/DesignReference';
import { NotFound } from '../features/common/NotFound';

/** Client routes (HashRouter → `/#/...`, no server SPA fallback needed). See README route table. */
export const ROUTES = [
  '/',
  '/models',
  '/models/new',
  '/models/:id',
  '/models/:id/edit',
  '/hosts',
  '/studies',
  '/studies/:name/edit',
  '/runs',
  '/runs/new',
  '/runs/:id',
  '/results/:study',
  '/comparisons/:study',
  '/charts/:study',
  '/inspect',
  '/inspect/:ref',
  '/efficiency/:study',
  '/reports/:study',
] as const;

function AppRoutes() {
  const loc = useLocation();
  return (
    <Routes location={loc}>
      <Route path="/" element={<Home />} />
      <Route path="/models" element={<ModelsList />} />
      <Route path="/models/new" element={<ModelFormPage />} />
      <Route path="/models/:id" element={<ModelDetail />} />
      <Route path="/models/:id/edit" element={<ModelFormPage />} />
      <Route path="/hosts" element={<Hosts />} />
      <Route path="/studies" element={<StudiesList />} />
      <Route path="/studies/:name/edit" element={<StudyBuilder />} />
      <Route path="/runs" element={<RunsList />} />
      <Route path="/runs/new" element={<RunLauncher />} />
      <Route path="/runs/:id" element={<RunMonitor key={`${loc.pathname}${loc.search}`} />} />
      <Route path="/results" element={<StudyPicker area="results" />} />
      <Route path="/results/:study" element={<Results />} />
      <Route path="/comparisons" element={<StudyPicker area="comparisons" />} />
      <Route path="/comparisons/:study" element={<Comparisons />} />
      <Route path="/charts" element={<StudyPicker area="charts" />} />
      <Route path="/charts/:study" element={<Charts />} />
      <Route path="/inspect" element={<Inspector />} />
      <Route path="/inspect/:ref" element={<Inspector />} />
      <Route path="/efficiency" element={<StudyPicker area="efficiency" />} />
      <Route path="/efficiency/:study" element={<Efficiency />} />
      <Route path="/reports" element={<StudyPicker area="reports" />} />
      <Route path="/reports/:study" element={<Reports />} />
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}

function Root() {
  const loc = useLocation();
  // Design-reference harness renders the non-screen Figma boards without the app shell.
  if (loc.pathname.startsWith('/design/')) return <DesignReference />;
  return (
    <ServiceGate>
      {(health) => (
        <ShellDataProvider health={health}>
          <PageMetaProvider>
            <Shell>
              <AppRoutes />
            </Shell>
          </PageMetaProvider>
        </ShellDataProvider>
      )}
    </ServiceGate>
  );
}

export function App() {
  return (
    <ThemeProvider>
      <UiProvider>
        <HashRouter>
          <Root />
        </HashRouter>
      </UiProvider>
    </ThemeProvider>
  );
}
