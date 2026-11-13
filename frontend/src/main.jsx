import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App';
import { FxProvider } from './fx/FxContext';
import { CatalogProvider } from './context/CatalogContext';
import { AuthProvider } from './context/AuthContext';
import { AuthGate } from './components/auth/AuthGate';
import { RunEventsProvider } from './hooks/useRunEvents';
import { AvatarSheet } from './components/cyber/AvatarSheet';

import '@fontsource/rajdhani/latin-400.css';
import '@fontsource/rajdhani/latin-500.css';
import '@fontsource/rajdhani/latin-600.css';
import '@fontsource/rajdhani/latin-700.css';
import '@fontsource/share-tech-mono/latin-400.css';
import '@fontsource/orbitron/latin-700.css';
import '@fontsource/orbitron/latin-900.css';

import './styles/tokens.css';
import './styles/animations.css';
import './styles/globals.css';
import './styles/layout.css';
import './styles/components.css';
import './styles/command.css';
import './styles/agents.css';
import './styles/telemetry.css';
import './styles/tasks.css';
import './styles/cyber.css';
import './styles/cyber-components.css';
import './styles/console.css';
import './styles/responsive.css';
import './styles/avatars.css';
import './styles/fx.css';
import './styles/runs.css';
import './styles/auth.css';

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <FxProvider>
      <AuthProvider>
        <AuthGate>
          <CatalogProvider>
            <RunEventsProvider>
              {window.location.search.includes('avatars') ? <AvatarSheet /> : <App />}
            </RunEventsProvider>
          </CatalogProvider>
        </AuthGate>
      </AuthProvider>
    </FxProvider>
  </React.StrictMode>
);
