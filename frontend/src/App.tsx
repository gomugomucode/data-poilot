import { useState, useEffect, useCallback } from 'react';
import { Header, type WorkflowPhase } from './components/Header';
import { UploadZone } from './components/UploadZone';
import { DatasetOverview } from './components/DatasetOverview';
import { DiscoveryCTA } from './components/DiscoveryCTA';
import { DiscoveryProgress } from './components/DiscoveryProgress';
import { DiscoveryReportView } from './components/DiscoveryReportView';
import { ErrorState } from './components/ErrorState';
import { LandingShowcase } from './components/LandingShowcase';
import { createSampleDatasetFile } from './utils/sampleDataset';
import { uploadDataset, profileDataset } from './api/datasets';
import { discoverPatternsStream, checkHealth } from './api/discovery';
import type {
  DatasetSummary,
  ProfileReport,
  DiscoveryResponse,
  HealthResponse,
} from './api/types';

type AppStep = 'idle' | 'uploading' | 'ready' | 'discovering' | 'complete' | 'error';

export function App() {
  const [step, setStep] = useState<AppStep>('idle');
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthLoading, setHealthLoading] = useState(true);
  const [healthWaking, setHealthWaking] = useState(false);
  const [healthAttemptKey, setHealthAttemptKey] = useState(0);

  // Active dataset state
  const [dataset, setDataset] = useState<DatasetSummary | null>(null);
  const [profile, setProfile] = useState<ProfileReport | null>(null);
  const [isLoadingProfile, setIsLoadingProfile] = useState(false);

  // Discovery state (8–12 recommended sweet spot)
  const [maxFindings, setMaxFindings] = useState<number>(8);
  const [discoveryReport, setDiscoveryReport] = useState<DiscoveryResponse | null>(null);
  const [isSynthesizing, setIsSynthesizing] = useState<boolean>(false);
  const [activeStageId, setActiveStageId] = useState<string | null>(null);
  const [stageDetail, setStageDetail] = useState<string | null>(null);

  // Errors
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [generalError, setGeneralError] = useState<string | null>(null);

  const retryHealth = useCallback(() => {
    setHealthLoading(true);
    setHealthWaking(false);
    setHealthAttemptKey((k) => k + 1);
  }, []);

  // Check backend health with automatic retries to survive Render free-tier cold starts (~45-65s)
  useEffect(() => {
    let cancelled = false;
    let activeController: AbortController | null = null;
    const wakeTimer = window.setTimeout(() => {
      if (!cancelled) setHealthWaking(true);
    }, 3500);

    const probeWithRetries = async () => {
      const maxAttempts = 5;
      for (let attempt = 1; attempt <= maxAttempts; attempt++) {
        if (cancelled) return;
        const controller = new AbortController();
        activeController = controller;
        const timeoutId = window.setTimeout(() => controller.abort(), 25000);
        try {
          const data = await checkHealth(controller.signal);
          window.clearTimeout(timeoutId);
          if (!cancelled) {
            setHealth(data);
            setHealthLoading(false);
            setHealthWaking(false);
          }
          return;
        } catch {
          window.clearTimeout(timeoutId);
          if (cancelled) return;
          setHealthWaking(true);
          if (attempt < maxAttempts) {
            await new Promise((r) => window.setTimeout(r, 3000));
          }
        }
      }
      if (!cancelled) {
        setHealth(null);
        setHealthLoading(false);
        setHealthWaking(false);
      }
    };

    void probeWithRetries();

    return () => {
      cancelled = true;
      window.clearTimeout(wakeTimer);
      activeController?.abort();
    };
  }, [healthAttemptKey]);

  // Upload handler
  const handleUploadFile = async (file: File) => {
    setUploadError(null);
    setGeneralError(null);
    setStep('uploading');

    try {
      const summary = await uploadDataset(file);
      setDataset(summary);
      setStep('ready');
      if (!health) retryHealth();

      // Fetch profile asynchronously in background to enrich overview
      setIsLoadingProfile(true);
      profileDataset(summary.dataset_id)
        .then((prof) => {
          setProfile(prof);
          setIsLoadingProfile(false);
        })
        .catch(() => {
          setIsLoadingProfile(false);
        });
    } catch (err: any) {
      setStep('idle');
      const isNetworkOrColdStart =
        err?.status === 0 || err?.status === 502 || err?.status === 503 || err?.status === 504;
      setUploadError(
        isNetworkOrColdStart
          ? 'Unable to reach the DataPilot backend yet. If hosted on Render free tier, it may be waking from sleep (~45–60s) — please retry in a moment.'
          : err.message ||
              'Failed to parse or upload the file. Please ensure it is a valid CSV or Excel spreadsheet.'
      );
    }
  };

  // Discovery action handler
  const handleDiscover = async (count: number) => {
    if (!dataset) return;

    setGeneralError(null);
    setIsSynthesizing(false);
    setActiveStageId('structure');
    setStageDetail(null);
    setStep('discovering');

    try {
      const report = await discoverPatternsStream(
        dataset.dataset_id,
        count,
        (stage, detail) => {
          setActiveStageId(stage);
          if (detail) setStageDetail(detail);
        },
        (partial) => {
          setDiscoveryReport(partial);
          setIsSynthesizing(true);
          setStep('complete');
        }
      );
      setDiscoveryReport(report);
      setIsSynthesizing(false);
      setStep('complete');
    } catch (err: any) {
      setIsSynthesizing(false);
      setStep('error');
      setGeneralError(
        err.message ||
          "DataPilot couldn't analyze this dataset. The backend analysis service may be unavailable or experienced an error."
      );
    }
  };

  // Reset to initial upload state
  const handleReset = () => {
    setDataset(null);
    setProfile(null);
    setDiscoveryReport(null);
    setIsSynthesizing(false);
    setUploadError(null);
    setGeneralError(null);
    setStep('idle');
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const workflowPhase: WorkflowPhase =
    step === 'idle' || step === 'uploading'
      ? 'upload'
      : step === 'ready'
      ? 'inspect'
      : 'discover';

  return (
    <div className="min-h-screen flex flex-col bg-[var(--bg)] text-[var(--text)] font-sans">
      <Header
        health={health}
        healthLoading={healthLoading}
        healthWaking={healthWaking}
        onRetryHealth={retryHealth}
        hasActiveDataset={!!dataset}
        onReset={handleReset}
        phase={workflowPhase}
      />

      <main className="flex-1 max-w-5xl w-full mx-auto px-4 sm:px-6 py-6 sm:py-8">
        {/* Step: IDLE (Upload zone + Landing showcase) */}
        {step === 'idle' && (
          <>
            <UploadZone
              onUploadFile={handleUploadFile}
              isUploading={false}
              uploadError={uploadError}
              onClearError={() => setUploadError(null)}
            />
            <LandingShowcase
              onLoadSample={() => handleUploadFile(createSampleDatasetFile())}
              onScrollToUpload={() => window.scrollTo({ top: 0, behavior: 'smooth' })}
              isUploading={false}
            />
          </>
        )}

        {/* Step: UPLOADING */}
        {step === 'uploading' && (
          <UploadZone
            onUploadFile={handleUploadFile}
            isUploading={true}
            uploadError={null}
          />
        )}

        {/* Step: READY (Dataset Loaded, CTA to discover) */}
        {step === 'ready' && dataset && (
          <div className="space-y-4">
            <DatasetOverview
              dataset={dataset}
              profile={profile}
              isLoadingProfile={isLoadingProfile}
              onRemoveDataset={handleReset}
            />

            <DiscoveryCTA
              onDiscover={handleDiscover}
              isDiscovering={false}
              maxFindings={maxFindings}
              onMaxFindingsChange={setMaxFindings}
            />
          </div>
        )}

        {/* Step: DISCOVERING (Staged progress) */}
        {step === 'discovering' && dataset && (
          <div className="space-y-5">
            <DatasetOverview
              dataset={dataset}
              profile={profile}
              isLoadingProfile={false}
              onRemoveDataset={handleReset}
            />

            <DiscoveryProgress activeStageId={activeStageId} stageDetail={stageDetail} />
          </div>
        )}

        {/* Step: COMPLETE (Discovery report & cards as the HERO) */}
        {step === 'complete' && discoveryReport && (
          <div className="space-y-4">
            <DiscoveryReportView
              report={discoveryReport}
              maxFindings={maxFindings}
              isDiscovering={isSynthesizing}
              onMaxFindingsChange={setMaxFindings}
              onRunAgain={(count) => handleDiscover(count)}
              onReset={handleReset}
            />
          </div>
        )}

        {/* Step: ERROR */}
        {step === 'error' && (
          <div className="space-y-5">
            {dataset && (
              <DatasetOverview
                dataset={dataset}
                profile={profile}
                isLoadingProfile={false}
                onRemoveDataset={handleReset}
              />
            )}

            <ErrorState
              message={
                generalError ||
                'An unexpected error occurred while communicating with DataPilot.'
              }
              onRetry={() => handleDiscover(maxFindings)}
              onReset={handleReset}
            />
          </div>
        )}
      </main>

      {/* Footer */}
      <footer className="no-print w-full border-t border-[var(--border)] py-4 text-xs text-[var(--text-muted)] bg-[var(--surface)]">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 flex flex-col sm:flex-row items-center justify-between gap-1 text-[11px]">
          <span>DataPilot — Questionless AI Dataset Discovery</span>
          <span className="font-mono text-[var(--text-muted)]">
            Calculated by DataPilot • Interpreted by AI
          </span>
        </div>
      </footer>
    </div>
  );
}

export default App;
