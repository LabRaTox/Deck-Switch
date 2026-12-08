import { useEffect, useRef, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

/**
 * Dialog über der Oberfläche: Klick auf den Hintergrund und Escape schließen,
 * das Scrollen der Seite dahinter wird angehalten.
 */
export function Modal({
  title,
  onClose,
  children,
  footer,
  className = "",
  width,
  height,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  className?: string;
  width?: number;
  /** Feste Höhe. Ohne sie wächst das Fenster mit dem Inhalt. */
  height?: number;
}) {
  const { t } = useTranslation();
  const hintergrund = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented) return;
      // Liegt ein Dialog über einem anderen, schließt Escape nur den oberen.
      // Die Reihenfolge der Listener hilft dabei nicht: Bis der untere dran
      // ist, kann der obere schon verschwunden sein. Deshalb verbraucht der
      // obere das Ereignis.
      const alle = document.querySelectorAll(".modal-backdrop");
      if (alle[alle.length - 1] !== hintergrund.current) return;
      event.preventDefault();
      onClose();
    };
    window.addEventListener("keydown", onKey);
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = previous;
    };
  }, [onClose]);

  return (
    <div ref={hintergrund} className="modal-backdrop" onClick={onClose}>
      <div
        className={`modal ${className}`}
        style={{
          ...(width ? { width: `min(${width}px, 100%)` } : {}),
          ...(height ? { height: `min(${height}px, 100%)` } : {}),
        }}
        onClick={(event) => event.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-label={title}
      >
        <header className="modal-head">
          <h2>{title}</h2>
          <button type="button" className="btn small" onClick={onClose}>
            {t("common.close")}
          </button>
        </header>

        <div className="modal-body">{children}</div>

        {footer && <footer className="modal-foot">{footer}</footer>}
      </div>
    </div>
  );
}
