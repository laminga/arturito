// Reúne los datos crudos que analizan los detectores automáticos (la lógica de decisión vive en checks.py).
(args) => {
	const root = document.querySelector(args.root) || document.body;
	const isVisible = (element) => {
		if (typeof element.checkVisibility === 'function') {
			return element.checkVisibility({ checkVisibilityCSS: true });
		}
		return element.offsetParent !== null;
	};

	const textNodes = [];
	const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
	let current = walker.nextNode();
	while (current !== null && textNodes.length < 2000) {
		const parent = current.parentElement;
		const text = current.textContent.trim();
		if (text !== '' && parent !== null && ['SCRIPT', 'STYLE', 'NOSCRIPT'].includes(parent.tagName) === false && isVisible(parent)) {
			textNodes.push(text);
		}
		current = walker.nextNode();
	}

	const links = Array.from(root.querySelectorAll('a')).filter(isVisible).map((anchor) => {
		const attributes = Array.from(anchor.attributes).map((attribute) => attribute.name);
		const prefixes = ['aria-', ...(args.behaviorPrefixes || [])];
		const hasBehavior = attributes.some((name) => prefixes.some((prefix) => name.startsWith(prefix)))
			|| anchor.getAttribute('role') === 'button';
		return {
			href: anchor.getAttribute('href'),
			text: anchor.textContent.trim().slice(0, 80),
			testid: anchor.getAttribute('data-testid'),
			hasBehavior,
		};
	});

	const images = Array.from(root.querySelectorAll('img')).filter(isVisible).map((image) => ({
		src: image.getAttribute('src'),
		complete: image.complete,
		naturalWidth: image.naturalWidth,
	}));

	const fieldValues = Array.from(root.querySelectorAll('input, textarea, select'))
		.filter((field) => field.type !== 'password' && field.type !== 'file' && field.type !== 'hidden')
		.map((field) => {
			if (field.tagName === 'SELECT') {
				return Array.from(field.selectedOptions).map((option) => option.textContent.trim()).join(' | ');
			}
			return field.value;
		});

	// Solo las regiones cuyo testid termina en .contenido nunca deben estar vacías; un listado puede estarlo legítimamente.
	const containerSelector = '[data-testid$=".contenido"]';
	const containers = Array.from(root.querySelectorAll(containerSelector)).filter(isVisible).map((element) => ({
		testid: element.getAttribute('data-testid'),
		hasContent: element.innerText.trim().length > 0 || element.querySelector('img, svg, input, table, select, textarea') !== null,
	}));

	// El ancho se mide sobre la página entera, no sobre `root`. Un elemento dentro de un contenedor con desplazamiento propio
	// (una tabla ancha en su caja) no ensancha la página, así que no se lo señala como responsable.
	const isInsideScroller = (element) => {
		for (let parent = element.parentElement; parent !== null && parent !== document.body; parent = parent.parentElement) {
			if (getComputedStyle(parent).overflowX !== 'visible') {
				return true;
			}
		}
		return false;
	};
	const describe = (element) => {
		const name = element.getAttribute('data-testid') || element.id || String(element.className).trim().split(/\s+/)[0];
		return element.tagName.toLowerCase() + (name === '' ? '' : '.' + name);
	};
	// En un celular el navegador ensancha la pantalla para mostrar todo el contenido: el ancho que debe caber es el del dispositivo.
	const viewportWidth = args.fitWidth || document.documentElement.clientWidth;
	const scrollWidth = document.documentElement.scrollWidth;
	const offenders = [];
	if (scrollWidth > viewportWidth) {
		for (const element of document.body.querySelectorAll('*')) {
			const rect = element.getBoundingClientRect();
			if (rect.width > 0 && rect.right > viewportWidth + 0.5 && getComputedStyle(element).position !== 'fixed'
				&& isVisible(element) && isInsideScroller(element) === false) {
				offenders.push({ element: describe(element), right: Math.round(rect.right) });
			}
		}
	}
	const overflow = { viewportWidth, scrollWidth, offenders: offenders.slice(0, 20) };

	return { text: root.innerText || '', textNodes, links, images, fieldValues, containers, overflow };
}
