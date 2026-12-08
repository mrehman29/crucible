import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
// @fontsource/inter is pinned to 4.5.15 (Inter 3.19): the Figma design renders with Inter 3.19, and
// Inter 4.x advance widths differ by up to 1.5px per word, which breaks compare:design.
import '@fontsource/inter/400.css';
import '@fontsource/inter/500.css';
import '@fontsource/inter/600.css';
import '@fontsource/jetbrains-mono/400.css';
import './styles/fonts.css';
import './styles/tokens.css';
import './styles/app.css';
import { App } from './app/App';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
