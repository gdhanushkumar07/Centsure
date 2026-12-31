import { ChevronLeft, ChevronRight } from "lucide-react";
import { useEffect, useState } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/AnnotationLayer.css";
import "react-pdf/dist/Page/TextLayer.css";
import { fetchDocumentBlobUrl } from "../api/client";

pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/build/pdf.worker.min.mjs",
  import.meta.url,
).toString();

interface PdfViewerProps {
  documentId: string;
  pageNo?: number;
  highlightBbox?: number[] | null;
}

const RENDER_WIDTH = 520;

export function PdfViewer({ documentId, pageNo = 1, highlightBbox }: PdfViewerProps) {
  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  const [numPages, setNumPages] = useState<number>(1);
  const [currentPage, setCurrentPage] = useState<number>(pageNo);
  const [pageDims, setPageDims] = useState<{ w: number; h: number } | null>(null);
  const [loadErr, setLoadErr] = useState<string | null>(null);

  useEffect(() => {
    setCurrentPage(pageNo);
  }, [pageNo, documentId]);

  useEffect(() => {
    let urlToRevoke: string | null = null;
    let active = true;
    setBlobUrl(null);
    setLoadErr(null);

    fetchDocumentBlobUrl(documentId)
      .then((url) => {
        if (!active) {
          URL.revokeObjectURL(url);
          return;
        }
        urlToRevoke = url;
        setBlobUrl(url);
      })
      .catch((err) => {
        if (active) setLoadErr(err instanceof Error ? err.message : "Failed to load PDF");
      });

    return () => {
      active = false;
      if (urlToRevoke) URL.revokeObjectURL(urlToRevoke);
    };
  }, [documentId]);

  const scale = pageDims ? RENDER_WIDTH / pageDims.w : 1;

  return (
    <div className="flex flex-col rounded-lg border border-slate-200 bg-slate-50">
      <div className="flex items-center justify-between border-b border-slate-200 bg-white px-3 py-2 text-xs text-slate-600 rounded-t-lg">
        <span className="font-medium">
          Page <span className="tabular-nums">{currentPage}</span> of{" "}
          <span className="tabular-nums">{numPages}</span>
        </span>
        <div className="flex items-center gap-1">
          <button
            type="button"
            disabled={currentPage <= 1}
            onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
            className="rounded p-1 hover:bg-slate-100 disabled:opacity-40"
            aria-label="Previous page"
          >
            <ChevronLeft className="h-4 w-4" />
          </button>
          <button
            type="button"
            disabled={currentPage >= numPages}
            onClick={() => setCurrentPage((p) => Math.min(numPages, p + 1))}
            className="rounded p-1 hover:bg-slate-100 disabled:opacity-40"
            aria-label="Next page"
          >
            <ChevronRight className="h-4 w-4" />
          </button>
        </div>
      </div>

      <div className="flex justify-center overflow-auto p-3">
        {loadErr && (
          <p className="py-10 text-sm text-rose-700">{loadErr}</p>
        )}
        {!blobUrl && !loadErr && (
          <p className="py-10 text-sm text-slate-500">Loading document preview…</p>
        )}
        {blobUrl && (
          <div className="relative inline-block shadow-sm">
            <Document
              file={blobUrl}
              onLoadSuccess={({ numPages: count }) => setNumPages(count)}
              loading={<p className="py-8 text-sm text-slate-500">Rendering PDF…</p>}
            >
              <Page
                pageNumber={currentPage}
                width={RENDER_WIDTH}
                onLoadSuccess={(page) => {
                  const vp = page.getViewport({ scale: 1 });
                  setPageDims({ w: vp.width, h: vp.height });
                }}
              />
            </Document>
            {highlightBbox && highlightBbox.length === 4 && currentPage === pageNo && pageDims && (
              <div
                aria-label="Highlighted source region"
                className="pointer-events-none absolute rounded-sm border-2 border-[#0f2544] bg-amber-300/30"
                style={{
                  left: highlightBbox[0] * scale - 2,
                  top: highlightBbox[1] * scale - 2,
                  width: Math.max(8, (highlightBbox[2] - highlightBbox[0]) * scale + 4),
                  height: Math.max(8, (highlightBbox[3] - highlightBbox[1]) * scale + 4),
                }}
              />
            )}
          </div>
        )}
      </div>
    </div>
  );
}
