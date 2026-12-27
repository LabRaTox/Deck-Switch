import { useEffect, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { api } from "../api/client";
import { discoverRows, firstRelease, popularRow, type PopularEntry } from "../lib/discover";
import { imagesFor } from "../lib/images";
import type { StorePlugin } from "../types";
import { UiIcon } from "./UiIcon";
import { Warnungen } from "./StoreView";
import { storeKurz, storeName } from "./storeTexte";

/** Die Startseite des Stores: was neu ist, was aktualisiert wurde, was gut ankommt. */
export function DiscoverView({
  catalog,
  installed,
  updates,
  categories,
  busy,
  onCategory,
  onInstall,
  onOpen,
}: {
  catalog: StorePlugin[] | null;
  installed: ReadonlySet<string>;
  updates: ReadonlySet<string>;
  /** Die Kategorien, in denen es etwas gibt. */
  categories: readonly string[];
  /** Die Kennung, die gerade installiert wird, sonst leer. */
  busy: string;
  onCategory: (category: string) => void;
  onInstall: (plugin: StorePlugin) => void;
  onOpen: (slug: string) => void;
}) {
  const { t, i18n } = useTranslation();
  const [popular, setPopular] = useState<{ days: number; plugins: PopularEntry[] } | null>(null);

  // Ohne diese Auskunft fehlt nur die eine Reihe.
  useEffect(() => {
    api
      .storePopular()
      .then(setPopular)
      .catch(() => setPopular(null));
  }, []);

  if (!catalog) return <p className="hint">{t("discover.loading")}</p>;
  if (catalog.length === 0) return <p className="empty-note">{t("discover.empty")}</p>;

  const rows = discoverRows(catalog);
  const liked = popularRow(catalog, popular?.plugins ?? []);
  const downloads = new Map(liked.map(({ plugin, recent }) => [plugin.slug, recent]));
  const tiles = (plugins: StorePlugin[], when: (plugin: StorePlugin) => string) =>
    plugins.map((plugin) => (
      <DiscoverTile
        key={plugin.slug}
        plugin={plugin}
        when={when(plugin)}
        installed={installed.has(plugin.slug)}
        update={updates.has(plugin.slug)}
        onOpen={() => onOpen(plugin.slug)}
      />
    ));
  const day = (time: number) => new Date(time).toLocaleDateString(i18n.language);
  const first = (plugin: StorePlugin) => day(firstRelease(plugin));
  const latest = (plugin: StorePlugin) =>
    `${plugin.latest.version} · ${day(Date.parse(plugin.latest.released_at))}`;

  return (
    <div className="discover">
      {categories.length > 0 && (
        <nav className="discover-categories" aria-label={t("discover.categories")}>
          {categories.map((category) => (
            <button key={category} type="button" onClick={() => onCategory(category)}>
              {t(`plugins.categories.${category}`)}
            </button>
          ))}
        </nav>
      )}
      {rows.hero && (
        <DiscoverBanner
          key={rows.hero.slug}
          plugin={rows.hero}
          installed={installed.has(rows.hero.slug)}
          busy={busy === rows.hero.slug}
          onInstall={onInstall}
          onOpen={onOpen}
        />
      )}
      {rows.fresh.length > 0 && (
        <DiscoverRow title={t("discover.fresh")}>{tiles(rows.fresh, first)}</DiscoverRow>
      )}
      {popular && liked.length > 0 && (
        <DiscoverRow title={t("discover.popular")}>
          {tiles(
            liked.map(({ plugin }) => plugin),
            (plugin) =>
              t("discover.downloads", { count: downloads.get(plugin.slug), days: popular.days }),
          )}
        </DiscoverRow>
      )}
      {rows.updated.length > 0 && (
        <DiscoverRow title={t("discover.updated")}>{tiles(rows.updated, latest)}</DiscoverRow>
      )}
      {rows.rated.length > 0 && (
        <DiscoverRow title={t("discover.rated")}>{tiles(rows.rated, latest)}</DiscoverRow>
      )}
    </div>
  );
}

/** Das neueste Plugin im Großformat, mit dem kurzen Weg zum Installieren. */
function DiscoverBanner({
  plugin,
  installed,
  busy,
  onInstall,
  onOpen,
}: {
  plugin: StorePlugin;
  installed: boolean;
  busy: boolean;
  onInstall: (plugin: StorePlugin) => void;
  onOpen: (slug: string) => void;
}) {
  const { t, i18n } = useTranslation();
  const name = storeName(plugin, i18n.language);
  const category = `plugins.categories.${plugin.category}`;

  return (
    <section className="discover-banner" aria-label={name}>
      <DiscoverCover plugin={plugin} name={name} />
      <div className="discover-banner-text">
        <span className="discover-banner-label">{t("discover.newest")}</span>
        <div className="discover-banner-title">
          <DiscoverIcon plugin={plugin} name={name} />
          <div>
            <h3>{name}</h3>
            <span>
              {t("store.byAuthor", { author: plugin.author })}
              {i18n.exists(category) && ` · ${t(category)}`}
            </span>
          </div>
        </div>
        <p>{storeKurz(plugin, i18n.language)}</p>
        {plugin.latest.warnings.length > 0 && !installed && (
          <Warnungen warnungen={plugin.latest.warnings} />
        )}
        <div className="row">
          {installed ? (
            <span className="tag-store">{t("discover.installed")}</span>
          ) : (
            <button
              type="button"
              className="btn primary"
              disabled={busy}
              onClick={() => onInstall(plugin)}
            >
              {busy ? t("store.installing") : t("store.install")}
            </button>
          )}
          <button type="button" className="btn" onClick={() => onOpen(plugin.slug)}>
            {t("discover.details")}
          </button>
        </div>
      </div>
    </section>
  );
}

/** Eine Reihe zum seitlichen Blättern. Pfeile gibt es nur, wo es weitergeht. */
function DiscoverRow({ title, children }: { title: string; children: ReactNode }) {
  const { t } = useTranslation();
  const track = useRef<HTMLDivElement>(null);
  const [more, setMore] = useState({ left: false, right: false });

  useEffect(() => {
    const el = track.current;
    if (!el) return;
    const measure = () => {
      const left = el.scrollLeft > 1;
      const right = el.scrollLeft + el.clientWidth < el.scrollWidth - 1;
      setMore((old) => (old.left === left && old.right === right ? old : { left, right }));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    el.addEventListener("scroll", measure, { passive: true });
    return () => {
      observer.disconnect();
      el.removeEventListener("scroll", measure);
    };
  }, [children]);

  const page = (direction: 1 | -1) => {
    const el = track.current;
    if (!el) return;
    // Um ganze Kacheln, damit links keine angeschnittene steht.
    const [first, second] = [...el.children] as HTMLElement[];
    const step = first && second ? second.offsetLeft - first.offsetLeft : el.clientWidth;
    const count = Math.max(1, Math.floor(el.clientWidth / step));
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    el.scrollBy({ left: direction * count * step, behavior: calm ? "auto" : "smooth" });
  };

  return (
    <section aria-label={title}>
      <h3>{title}</h3>
      <div className="discover-row">
        <div className={more.right ? "discover-track fade" : "discover-track"} ref={track}>
          {children}
        </div>
        {more.left && (
          <button
            type="button"
            className="discover-arrow left"
            aria-label={t("discover.back")}
            onClick={() => page(-1)}
          >
            <UiIcon name="arrow-left" size={18} />
          </button>
        )}
        {more.right && (
          <button
            type="button"
            className="discover-arrow right"
            aria-label={t("discover.forward")}
            onClick={() => page(1)}
          >
            <UiIcon name="arrow-right" size={18} />
          </button>
        )}
      </div>
    </section>
  );
}

function DiscoverTile({
  plugin,
  when,
  installed,
  update,
  onOpen,
}: {
  plugin: StorePlugin;
  when: string;
  installed: boolean;
  update: boolean;
  onOpen: () => void;
}) {
  const { t, i18n } = useTranslation();
  const name = storeName(plugin, i18n.language);
  const category = `plugins.categories.${plugin.category}`;

  return (
    <button type="button" className="discover-tile" onClick={onOpen}>
      <DiscoverCover plugin={plugin} name={name} />
      <span className="discover-info">
        <DiscoverIcon plugin={plugin} name={name} />
        <span className="discover-text">
          <strong>{name}</strong>
          <span>
            {t("store.byAuthor", { author: plugin.author })}
            {i18n.exists(category) && ` · ${t(category)}`}
          </span>
          <span>{storeKurz(plugin, i18n.language)}</span>
          <span className="discover-meta">
            {when}
            {plugin.rating.up > 0 && (
              <span className="discover-votes">
                <UiIcon name="thumb-up" size={13} /> {plugin.rating.up}
              </span>
            )}
            {(installed || update) && (
              <span className="tag-store">
                {t(update ? "discover.update" : "discover.installed")}
              </span>
            )}
          </span>
        </span>
      </span>
    </button>
  );
}

/**
 * Das große Bild: der erste Screenshot.
 *
 * Die Formate reichen vom flachen Streifen bis zum Hochformat. Gezeigt wird
 * das ganze Bild, dahinter liegt es noch einmal unscharf und füllt den Rand.
 * Ein Hochformat wäre so nur ein schmaler Strich, dort steht der obere Teil.
 */
function DiscoverCover({ plugin, name }: { plugin: StorePlugin; name: string }) {
  const [failed, setFailed] = useState(false);
  const [tall, setTall] = useState(false);
  const { i18n } = useTranslation();
  const { version, screenshot_urls, screenshot_urls_i18n } = plugin.latest;

  if (failed || imagesFor(i18n.language, screenshot_urls, screenshot_urls_i18n).length === 0) {
    return (
      <span className="discover-cover">
        <DiscoverIcon plugin={plugin} name={name} />
      </span>
    );
  }
  const src = api.storeScreenshotUrl(plugin.slug, version, 0, i18n.language);
  return (
    <span className="discover-cover">
      <img className="backdrop" src={src} alt="" loading="lazy" />
      <img
        className={tall ? "shot tall" : "shot"}
        src={src}
        alt=""
        loading="lazy"
        onLoad={({ currentTarget: img }) => setTall(img.naturalHeight > img.naturalWidth * 0.8)}
        onError={() => setFailed(true)}
      />
    </span>
  );
}

function DiscoverIcon({ plugin, name }: { plugin: StorePlugin; name: string }) {
  const [failed, setFailed] = useState(false);
  if (!plugin.latest.icon_url || failed) {
    return (
      <span className="discover-icon placeholder" aria-hidden="true">
        {name.slice(0, 1).toUpperCase()}
      </span>
    );
  }
  return (
    <img
      className="discover-icon"
      src={api.storeIconUrl(plugin.slug, plugin.latest.version)}
      alt=""
      loading="lazy"
      onError={() => setFailed(true)}
    />
  );
}
