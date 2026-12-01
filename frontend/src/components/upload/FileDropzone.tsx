import { useState, useCallback } from 'react';
import { useDropzone, DropzoneOptions } from 'react-dropzone';
import { UploadCloud, FileSpreadsheet, CheckCircle2, AlertCircle, Trash2 } from 'lucide-react';
import clsx from 'clsx';

interface FileDropzoneProps {
  onFileAccepted: (file: File) => void;
  accept?: Record<string, string[]>;
  label: string;
  sublabel?: string;
  disabled?: boolean;
}

const DEFAULT_ACCEPT: Record<string, string[]> = {
  'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': ['.xlsx'],
  'application/vnd.ms-excel': ['.xls'],
  'text/csv': ['.csv'],
};

export default function FileDropzone({
  onFileAccepted,
  accept = DEFAULT_ACCEPT,
  label,
  sublabel = 'Drag and drop .xlsx or .csv file here, or click to browse',
  disabled = false,
}: FileDropzoneProps) {
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const onDrop = useCallback<NonNullable<DropzoneOptions['onDrop']>>(
    (acceptedFiles, fileRejections) => {
      setErrorMessage(null);
      if (fileRejections.length > 0) {
        const rejection = fileRejections[0];
        const msg = rejection.errors[0]?.message || 'Invalid file format. Please upload .xlsx or .csv';
        setErrorMessage(msg);
        return;
      }

      if (acceptedFiles.length > 0) {
        const file = acceptedFiles[0];
        setSelectedFile(file);
        onFileAccepted(file);
      }
    },
    [onFileAccepted]
  );

  const { getRootProps, getInputProps, isDragActive, isDragReject } = useDropzone({
    onDrop,
    accept,
    multiple: false,
    disabled,
    maxSize: 50 * 1024 * 1024, // 50MB
  });

  const handleRemove = (e: React.MouseEvent) => {
    e.stopPropagation();
    setSelectedFile(null);
    setErrorMessage(null);
  };

  const formatFileSize = (bytes: number): string => {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  };

  return (
    <div className="space-y-3">
      <div
        {...getRootProps()}
        className={clsx(
          'relative border-2 border-dashed rounded-xl p-6 text-center cursor-pointer transition-all duration-200 select-none flex flex-col items-center justify-center min-h-[180px]',
          disabled && 'opacity-50 cursor-not-allowed bg-gray-50 border-gray-300',
          !disabled && !selectedFile && !isDragActive && 'border-gray-300 bg-white hover:border-blue-500 hover:bg-blue-50/20',
          isDragActive && !isDragReject && 'border-blue-600 bg-blue-50 scale-[1.01]',
          isDragReject && 'border-red-500 bg-red-50',
          selectedFile && 'border-green-500 bg-green-50/20'
        )}
      >
        <input {...getInputProps()} />

        {selectedFile ? (
          <div className="flex flex-col items-center w-full max-w-sm">
            <div className="w-12 h-12 rounded-full bg-green-100 flex items-center justify-center text-green-600 mb-2">
              <CheckCircle2 className="w-6 h-6" />
            </div>
            <p className="text-sm font-semibold text-gray-900 break-all">{selectedFile.name}</p>
            <p className="text-xs text-gray-500 mt-0.5">{formatFileSize(selectedFile.size)}</p>

            <div className="mt-3 flex items-center gap-2">
              <span className="text-xs text-green-700 bg-green-100 px-2.5 py-0.5 rounded-full font-medium">
                Ready for upload
              </span>
              <button
                type="button"
                onClick={handleRemove}
                className="text-xs text-red-600 hover:text-red-800 flex items-center gap-1 px-2 py-0.5 rounded hover:bg-red-50 transition-colors"
              >
                <Trash2 className="w-3.5 h-3.5" />
                <span>Remove</span>
              </button>
            </div>
          </div>
        ) : (
          <div className="flex flex-col items-center">
            <div
              className={clsx(
                'w-12 h-12 rounded-full flex items-center justify-center mb-3 transition-colors',
                isDragActive ? 'bg-blue-200 text-blue-700' : 'bg-blue-50 text-blue-600'
              )}
            >
              {isDragActive ? <UploadCloud className="w-6 h-6 animate-bounce" /> : <FileSpreadsheet className="w-6 h-6" />}
            </div>
            <h4 className="text-sm font-semibold text-gray-900">{label}</h4>
            <p className="text-xs text-gray-500 mt-1 max-w-xs">{sublabel}</p>
            <span className="mt-3 inline-flex items-center text-xs font-semibold text-blue-600 bg-blue-50 px-3 py-1 rounded-md border border-blue-200 hover:bg-blue-100">
              Select Document
            </span>
          </div>
        )}
      </div>

      {errorMessage && (
        <div className="flex items-center gap-2 text-xs text-red-600 bg-red-50 p-2.5 rounded-lg border border-red-200">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{errorMessage}</span>
        </div>
      )}
    </div>
  );
}
