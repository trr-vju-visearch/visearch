const MARK_OPEN_TOKEN = '\u0000VISEARCH_MARK_OPEN\u0000';
const MARK_CLOSE_TOKEN = '\u0000VISEARCH_MARK_CLOSE\u0000';

const HTML_ENTITY_DECODE: Record<string, string> = {
	'&amp;': '&',
	'&lt;': '<',
	'&gt;': '>',
	'&quot;': '"',
	'&#39;': "'",
	'&#x27;': "'"
};

const HTML_ESCAPE_MAP: Record<string, string> = {
	'&': '&amp;',
	'<': '&lt;',
	'>': '&gt;',
	'"': '&quot;',
	"'": '&#39;'
};

/**
 * Defense-in-depth XSS sanitizer for backend snippet strings before Svelte `{@html ...}`.
 * Strips all attributes/tags except exact `<mark>` and `</mark>` pairs and escapes all text.
 */
export function sanitizeSnippetHtml(rawHtml: string | null | undefined): string {
	if (!rawHtml) return '';

	// 1. Preserve only bare <mark> and </mark> tags (case-insensitive, zero attributes allowed)
	let working = rawHtml
		.replace(/<mark>/gi, MARK_OPEN_TOKEN)
		.replace(/<\/mark>/gi, MARK_CLOSE_TOKEN);

	// 2. Decode common HTML entities once so already-escaped text from backend is not double-escaped
	working = working.replace(/&(amp|lt|gt|quot|#39|#x27);/gi, (match) => {
		return HTML_ENTITY_DECODE[match.toLowerCase()] ?? match;
	});

	// 3. Escape every HTML metacharacter (neutralizing any <script>, <img onerror=...>, etc.)
	working = working.replace(/[&<>"']/g, (ch) => HTML_ESCAPE_MAP[ch] ?? ch);

	// 4. Restore safe literal <mark> and </mark> tags
	return working
		.replaceAll(MARK_OPEN_TOKEN, '<mark class="rounded-xs bg-amber-200/70 px-0.5 text-foreground dark:bg-amber-400/25">')
		.replaceAll(MARK_CLOSE_TOKEN, '</mark>');
}
