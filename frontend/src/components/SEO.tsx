interface SEOProps {
  title: string;
  description: string;
  keywords: string;
  canonical?: string;
  ogImage?: string;
  noIndex?: boolean;
  jsonLd?: Record<string, unknown>;
}

const BASE_URL = 'https://infinityboost.me';
const DEFAULT_IMAGE = `${BASE_URL}/WoW_The_War_Within_Clash_Alleria_Wallpaper_Logo_1080x1920.webp`;

/** Escape < to prevent </script> injection in inline JSON-LD blocks */
function safeJsonLd(data: Record<string, unknown>): string {
  return JSON.stringify(data).replace(/</g, '\\u003c');
}

export function SEO({
  title,
  description,
  keywords,
  canonical,
  ogImage = DEFAULT_IMAGE,
  noIndex = false,
  jsonLd
}: SEOProps) {
  const fullTitle = title.includes('Infinity Boost') ? title : `${title} | Infinity Boost`;
  const canonicalUrl = canonical || `${BASE_URL}${window.location.pathname}`;

  return (
    <>
      {/* Primary Meta Tags */}
      <title>{fullTitle}</title>
      <meta name="title" content={fullTitle} />
      <meta name="description" content={description} />
      <meta name="keywords" content={keywords} />
      {noIndex ? (
        <meta name="robots" content="noindex, nofollow" />
      ) : (
        <meta name="robots" content="index, follow" />
      )}
      <link rel="canonical" href={canonicalUrl} />

      {/* Open Graph / Facebook */}
      <meta property="og:type" content="website" />
      <meta property="og:url" content={canonicalUrl} />
      <meta property="og:title" content={fullTitle} />
      <meta property="og:description" content={description} />
      <meta property="og:image" content={ogImage} />

      {/* Twitter Card */}
      <meta name="twitter:card" content="summary_large_image" />
      <meta name="twitter:url" content={canonicalUrl} />
      <meta name="twitter:title" content={fullTitle} />
      <meta name="twitter:description" content={description} />
      <meta name="twitter:image" content={ogImage} />

      {/* Structured Data (JSON-LD) — Site-wide */}
      <script type="application/ld+json">
        {safeJsonLd({
          "@context": "https://schema.org",
          "@type": "WebSite",
          "name": "Infinity Boost",
          "url": BASE_URL,
          "potentialAction": {
            "@type": "SearchAction",
            "target": `${BASE_URL}/services?q={search_term_string}`,
            "query-input": "required name=search_term_string"
          }
        })}
      </script>

      {/* Page-specific JSON-LD */}
      {jsonLd && (
        <script type="application/ld+json">
          {safeJsonLd(jsonLd)}
        </script>
      )}
    </>
  );
}
