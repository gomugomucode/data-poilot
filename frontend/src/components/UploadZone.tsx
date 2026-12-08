import React, { useState, useRef } from 'react';
import { UploadCloud, AlertCircle, Sparkles, ArrowRight, ShieldCheck } from 'lucide-react';
import { createSampleDatasetFile } from '../utils/sampleDataset';

interface UploadZoneProps {
  onUploadFile: (file: File) => void;
  isUploading: boolean;
  uploadError: string | null;
  onClearError?: () => void;
}

const ACCEPTED_EXTENSIONS = ['.csv', '.xlsx', '.xls'];

export const UploadZone: React.FC<UploadZoneProps> = ({
  onUploadFile,
  isUploading,
  uploadError,
  onClearError,
}) => {
  const [isDragOver, setIsDragOver] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    if (!isUploading) setIsDragOver(true);
  };

  const handleDragLeave = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragOver(false);
  };

  const validateAndUpload = (file: File) => {
    setValidationError(null);
    if (onClearError) onClearError();

    const lowerName = file.name.toLowerCase();
    if (!ACCEPTED_EXTENSIONS.some((ext) => lowerName.endsWith(ext))) {
      setValidationError('Unsupported file format. Please upload a .csv, .xlsx, or .xls file.');
      return;
    }

    const maxSizeBytes = 50 * 1024 * 1024;
    if (file.size > maxSizeBytes) {
      setValidationError('File size exceeds the 50 MB limit.');
      return;
    }

    if (file.size === 0) {
      setValidationError('The selected file is empty.');
      return;
    }

    onUploadFile(file);
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragOver(false);

    if (!isUploading && e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      validateAndUpload(e.dataTransfer.files[0]);
    }
  };

  const handleFileInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files.length > 0) {
      validateAndUpload(e.target.files[0]);
    }
  };

  const handleTriggerPicker = () => {
    if (fileInputRef.current && !isUploading) {
      fileInputRef.current.value = '';
      fileInputRef.current.click();
    }
  };

  const handleLoadDemoDataset = () => {
    validateAndUpload(createSampleDatasetFile());
  };

  const activeError = validationError || uploadError;

  return (
    <div className="w-full py-2 sm:py-6">
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-10 items-center">
        {/* Left: Editorial Value Proposition */}
        <div className="lg:col-span-6 space-y-5">
          <div className="inline-flex items-center gap-2 rounded-full border border-[var(--border)] bg-[var(--surface)] px-3 py-1 text-[11px] font-mono uppercase tracking-wider text-[var(--text-muted)]">
            <span className="h-1.5 w-1.5 rounded-full bg-[var(--accent)]" />
            <span>Deterministic Research Instrument · 9 Sweeps</span>
          </div>

          <h1 className="font-display text-3xl sm:text-[2.35rem] font-bold tracking-tight text-[var(--text)] leading-[1.1]">
            Upload a file. DataPilot finds the interesting patterns automatically — no questions needed.
          </h1>

          <p className="text-sm sm:text-base text-[var(--text-muted)] leading-relaxed max-w-lg">
            Drop any CSV or Excel table. Python computes 100% of every correlation,
            trend shift, outlier driver, and quality risk—while AI translates verified
            statistics into a calm, cautious research brief.
          </p>

          {/* Subtle hairline trust ledger (no box soup) */}
          <dl className="divide-y divide-[var(--border)] border-t border-b border-[var(--border)] text-xs">
            <div className="py-2.5 flex items-baseline justify-between gap-4">
              <dt className="font-mono uppercase tracking-wider text-[10px] text-[var(--text-muted)]">
                01 · Sweeps
              </dt>
              <dd className="text-[var(--text)] font-medium text-right">
                9 automated statistical sweeps — zero prompts required
              </dd>
            </div>
            <div className="py-2.5 flex items-baseline justify-between gap-4">
              <dt className="font-mono uppercase tracking-wider text-[10px] text-[var(--text-muted)]">
                02 · Math
              </dt>
              <dd className="text-[var(--text)] font-medium text-right">
                100% Pandas &amp; NumPy computation — zero LLM guesswork
              </dd>
            </div>
            <div className="py-2.5 flex items-baseline justify-between gap-4">
              <dt className="font-mono uppercase tracking-wider text-[10px] text-[var(--text-muted)]">
                03 · Output
              </dt>
              <dd className="text-[var(--text)] font-medium text-right">
                Ranked Discovery Report with charts, FDR checks &amp; raw JSON
              </dd>
            </div>
          </dl>
        </div>

        {/* Right: Tactile Upload Surface */}
        <div className="lg:col-span-6">
          <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 sm:p-6 shadow-xs">
            <input
              ref={fileInputRef}
              id="dataset-file-input"
              type="file"
              accept=".csv,.xlsx,.xls,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.ms-excel"
              onChange={handleFileInputChange}
              className="sr-only"
              disabled={isUploading}
            />

            <button
              type="button"
              onDragOver={handleDragOver}
              onDragLeave={handleDragLeave}
              onDrop={handleDrop}
              onClick={handleTriggerPicker}
              disabled={isUploading}
              className={`w-full rounded-xl border-2 border-dashed p-8 sm:p-10 text-center transition-all duration-150 cursor-pointer bg-instrument-grid ${
                isDragOver
                  ? 'border-[var(--accent)] bg-[var(--accent-soft)]'
                  : 'border-[var(--border-strong)] bg-[var(--surface-subtle)] hover:border-[var(--accent)] hover:bg-[var(--accent-soft)]/45'
              } ${isUploading ? 'opacity-75 cursor-wait' : ''}`}
            >
              <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-xl border border-[var(--border)] bg-[var(--surface)] text-[var(--text)] mb-4 shadow-2xs">
                {isUploading ? (
                  <div className="h-5 w-5 border-2 border-[var(--accent)] border-t-transparent rounded-full animate-spin" />
                ) : (
                  <UploadCloud className="h-5 w-5 text-[var(--accent)]" />
                )}
              </div>

              {isUploading ? (
                <div className="space-y-1">
                  <p className="font-display text-base font-semibold text-[var(--text)]">
                    Parsing &amp; profiling dataset…
                  </p>
                  <p className="text-xs text-[var(--text-muted)] font-mono">
                    Detecting schema, types, and null ratios
                  </p>
                </div>
              ) : (
                <div className="space-y-2">
                  <p className="font-display text-base font-semibold text-[var(--text)]">
                    Drop your dataset here
                  </p>
                  <p className="text-xs text-[var(--text-muted)]">
                    or{' '}
                    <span className="text-[var(--accent)] font-semibold underline underline-offset-2">
                      browse from your computer
                    </span>
                  </p>
                  <div className="pt-2 flex items-center justify-center gap-1.5 text-[11px] font-mono text-[var(--text-muted)]">
                    <span className="rounded border border-[var(--border)] bg-[var(--surface)] px-1.5 py-0.5">.csv</span>
                    <span className="rounded border border-[var(--border)] bg-[var(--surface)] px-1.5 py-0.5">.xlsx</span>
                    <span className="rounded border border-[var(--border)] bg-[var(--surface)] px-1.5 py-0.5">.xls</span>
                    <span className="pl-1">• Up to 50 MB</span>
                  </div>
                </div>
              )}
            </button>

            {/* Error callout if file invalid or upload rejected */}
            {activeError && (
              <div
                role="alert"
                className="mt-4 flex items-start gap-2.5 rounded-lg border border-rose-200 bg-[var(--signal-rose-soft)] p-3 text-xs text-rose-900"
              >
                <AlertCircle className="h-4 w-4 shrink-0 text-[var(--signal-rose)] mt-0.5" />
                <div className="flex-1">
                  <p className="font-semibold">Upload rejected</p>
                  <p className="mt-0.5 text-rose-800">{activeError}</p>
                </div>
              </div>
            )}

            {/* Footer bar: Sample data + privacy note */}
            <div className="mt-4 pt-4 border-t border-[var(--border)] flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="flex items-center gap-1.5 text-[11px] text-[var(--text-muted)]">
                <ShieldCheck className="h-3.5 w-3.5 text-[var(--signal-teal)] shrink-0" />
                <span>Private UUID session · No public listing</span>
              </div>

              <button
                type="button"
                onClick={handleLoadDemoDataset}
                disabled={isUploading}
                className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--surface-subtle)] px-3 py-1.5 text-xs font-semibold text-[var(--text)] hover:bg-[var(--surface-muted)] transition-colors cursor-pointer disabled:opacity-50"
              >
                <Sparkles className="h-3.5 w-3.5 text-[var(--accent)]" />
                <span>Try 160-row retail sample</span>
                <ArrowRight className="h-3 w-3 text-[var(--text-muted)]" />
              </button>
            </div>

            <div className="mt-3 pt-2.5 border-t border-[var(--border)]/60 flex items-center justify-between gap-2 text-[10px] font-mono uppercase tracking-wider text-[var(--text-muted)]">
              <span>Outputs: Ranked Research Brief · Charts · .md / PDF</span>
              <span className="hidden sm:inline text-[var(--signal-teal)] font-semibold">
                No chat prompt required
              </span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
