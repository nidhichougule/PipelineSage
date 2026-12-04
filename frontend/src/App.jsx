import React, { useEffect, useState } from 'react';
import Sidebar from './components/Sidebar';
import Header from './components/Header';
import Dashboard from './pages/Dashboard';
import WorkflowRuns from './pages/WorkflowRuns';
import Diagnosis from './pages/Diagnosis';
import Settings from './pages/Settings';
import { checkHealth, getDefaultRepoConfig } from './services/api';

export default function App() {
  const [activeTab, setActiveTab] = useState('dashboard');
  const [selectedRunId, setSelectedRunId] = useState(null);
  const [repoConfig, setRepoConfig] = useState(() => getDefaultRepoConfig());
  const [dataMode, setDataMode] = useState('live');
  const [backendOnline, setBackendOnline] = useState(false);

  useEffect(() => {
    let cancelled = false;
    checkHealth()
      .then(() => {
        if (!cancelled) setBackendOnline(true);
      })
      .catch(() => {
        if (!cancelled) setBackendOnline(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const handleSelectRun = (runId) => {
    setSelectedRunId(runId);
    setActiveTab('diagnosis');
  };

  const handleToggleDataMode = () => {
    setDataMode((prev) => (prev === 'live' ? 'demo' : 'live'));
  };

  const getPageTitle = () => {
    switch (activeTab) {
      case 'dashboard':
        return 'Engineering Overview & Health';
      case 'runs':
        return 'Workflow Runs';
      case 'diagnosis':
        return selectedRunId ? `Diagnosis for Run #${selectedRunId}` : 'Failure Diagnosis';
      case 'settings':
        return 'Repository & Engine Settings';
      default:
        return 'PipelineSage';
    }
  };

  return (
    <div className="app-container">
      <Sidebar activeTab={activeTab} setActiveTab={setActiveTab} />
      <div className="main-wrapper">
        <Header
          title={getPageTitle()}
          repoConfig={repoConfig}
          dataMode={dataMode}
          onToggleDataMode={handleToggleDataMode}
          backendOnline={backendOnline}
        />
        <main className="content-body">
          {activeTab === 'dashboard' && (
            <Dashboard
              repoConfig={repoConfig}
              dataMode={dataMode}
              onSwitchToDemo={() => setDataMode('demo')}
              onSelectRun={handleSelectRun}
            />
          )}
          {activeTab === 'runs' && (
            <WorkflowRuns
              repoConfig={repoConfig}
              dataMode={dataMode}
              onSwitchToDemo={() => setDataMode('demo')}
              onSelectRun={handleSelectRun}
            />
          )}
          {activeTab === 'diagnosis' && (
            <Diagnosis
              runId={selectedRunId}
              repoConfig={repoConfig}
              dataMode={dataMode}
              onSwitchToDemo={() => setDataMode('demo')}
              onBack={() => setActiveTab('runs')}
            />
          )}
          {activeTab === 'settings' && (
            <Settings
              repoConfig={repoConfig}
              onUpdateRepoConfig={(next) => {
                setRepoConfig(next);
                setSelectedRunId(null);
              }}
              backendOnline={backendOnline}
              onRefreshHealth={() =>
                checkHealth()
                  .then(() => setBackendOnline(true))
                  .catch(() => setBackendOnline(false))
              }
            />
          )}
        </main>
      </div>
    </div>
  );
}
