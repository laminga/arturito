// Serializa el DOM visible de un contenedor como HTML reducido, una línea por elemento o texto.
// Conserva data-testid, estados y los valores vivos de los campos; omite scripts, estilos y clases utilitarias.
(args) => {
	const KEPT_ATTRIBUTES = new Set([
		'id', 'name', 'type', 'checked', 'selected', 'disabled', 'readonly', 'required', 'hidden', 'href', 'src', 'alt',
		'title', 'for', 'role', 'placeholder', 'min', 'max', 'maxlength', 'multiple', 'accept', 'action', 'method',
		'target', 'colspan', 'rowspan', 'open', 'download', 'data-testid', 'data-id', 'data-key',
	]);
	const SKIPPED_TAGS = new Set(['SCRIPT', 'STYLE', 'LINK', 'NOSCRIPT', 'TEMPLATE', 'META', 'HEAD', 'SVG', 'PATH']);
	const VOID_TAGS = new Set(['area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr']);
	const UTILITY_CLASS = /^(d|m[tbxysel]?|p[tbxysel]?|g|gap|col|row|w|h|text|bg|border|flex|align|justify|order|fw|fs|lh|rounded|shadow|float|position|top|bottom|start|end|overflow|opacity|z|bi|visually)(-|$)/;
	const masks = (args.masks || []).map((source) => new RegExp(source, 'g'));
	const excluded = args.exclude || [];

	const root = document.querySelector(args.root) || document.body;
	const lines = [];

	const mask = (text) => {
		let result = text;
		for (const pattern of masks) {
			result = result.replace(pattern, '<MASK>');
		}
		return result;
	};

	const escapeAttribute = (value) => value.replace(/&/g, '&amp;').replace(/"/g, '&quot;');
	const escapeText = (value) => value.replace(/&/g, '&amp;').replace(/</g, '&lt;');

	const isHidden = (element) => {
		if (typeof element.checkVisibility === 'function') {
			return element.checkVisibility({ checkVisibilityCSS: true }) === false;
		}
		return element.offsetParent === null && getComputedStyle(element).position !== 'fixed';
	};

	const keptClasses = (element) => {
		const tokens = Array.from(element.classList).filter((token) => UTILITY_CLASS.test(token) === false);
		return tokens.join(' ');
	};

	const attributeList = (element, hiddenTop) => {
		const pairs = [];
		for (const attribute of Array.from(element.attributes)) {
			const name = attribute.name;
			if (KEPT_ATTRIBUTES.has(name) || name.startsWith('aria-')) {
				let value = attribute.value;
				if (value.startsWith('data:')) {
					value = 'data:…';
				}
				pairs.push([name, mask(value)]);
			}
		}
		const classes = keptClasses(element);
		if (classes !== '') {
			pairs.push(['class', classes]);
		}
		const tag = element.tagName;
		if (tag === 'INPUT' || tag === 'TEXTAREA') {
			if (element.type === 'checkbox' || element.type === 'radio') {
				pairs.push(['data-arturito-checked', String(element.checked)]);
			} else if (element.type !== 'file' && element.type !== 'password') {
				pairs.push(['value', mask(element.value)]);
			} else if (element.type === 'file') {
				pairs.push(['data-arturito-files', String(element.files ? element.files.length : 0)]);
			}
		}
		if (tag === 'SELECT') {
			const selected = Array.from(element.selectedOptions).map((option) => option.textContent.trim());
			pairs.push(['data-arturito-selected', mask(selected.join(' | '))]);
		}
		if (hiddenTop) {
			pairs.push(['data-arturito-hidden', 'true']);
		}
		return pairs.map(([name, value]) => ' ' + name + '="' + escapeAttribute(value) + '"').join('');
	};

	const walk = (node, depth, parentHidden) => {
		const indent = '  '.repeat(depth);
		if (node.nodeType === Node.TEXT_NODE) {
			const text = node.textContent.replace(/\s+/g, ' ').trim();
			if (text !== '') {
				lines.push(indent + escapeText(mask(text)));
			}
			return;
		}
		if (node.nodeType !== Node.ELEMENT_NODE) {
			return;
		}
		const tag = node.tagName;
		if (SKIPPED_TAGS.has(tag.toUpperCase())) {
			return;
		}
		for (const selector of excluded) {
			if (node.matches(selector)) {
				return;
			}
		}
		const hidden = isHidden(node);
		const hiddenTop = hidden && parentHidden === false;
		const name = tag.toLowerCase();
		const open = '<' + name + attributeList(node, hiddenTop) + '>';
		if (VOID_TAGS.has(name)) {
			lines.push(indent + open);
			return;
		}
		lines.push(indent + open);
		for (const child of Array.from(node.childNodes)) {
			walk(child, depth + 1, hidden);
		}
		lines.push(indent + '</' + name + '>');
	};

	walk(root, 0, false);
	return lines.join('\n');
}
