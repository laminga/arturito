/* Indicador de Arturito en pantalla: qué escenario corre, en qué paso va y la cuenta regresiva de inactividad.
 *
 * Python avisa cada avance con window.__arturitoHud.beat(...). Si Python deja de avisar (la corrida está colgada),
 * esta página sigue calculando el tiempo transcurrido por su cuenta y muestra la cuenta regresiva de cierre.
 * El estado se conserva entre navegaciones en sessionStorage.
 */
(() => {
	// Un marco hijo (un iframe de la página) no lleva indicador: el avance se informa solo desde la página principal.
	if (window.top !== window) {
		return;
	}
	if (window.__arturitoHud) {
		return;
	}
	const STORAGE_KEY = 'arturito.hud';
	const config = window.__arturitoHudConfig || {};
	const canStore = location.protocol === 'http:' || location.protocol === 'https:';

	const state = {
		scenario: config.scenario || '',
		alias: '',
		step: 'iniciando',
		lastBeat: Date.now(),
		idleLimitMs: (config.idleSeconds || 0) * 1000,
		countdownMs: (config.countdownSeconds || 0) * 1000,
		suspended: false,
		hidden: false,
	};

	if (canStore) {
		const saved = sessionStorage.getItem(STORAGE_KEY);
		if (saved !== null) {
			Object.assign(state, JSON.parse(saved));
		}
	}

	const save = () => {
		if (canStore) {
			sessionStorage.setItem(STORAGE_KEY, JSON.stringify(state));
		}
	};

	let box = null;
	const build = () => {
		box = document.createElement('div');
		box.id = '__arturito-hud';
		box.setAttribute('data-arturito-hud', 'true');
		box.setAttribute('aria-hidden', 'true');
		box.style.cssText = [
			'position:fixed', 'right:8px', 'bottom:8px', 'z-index:2147483647', 'max-width:420px',
			'font:12px/1.4 system-ui,sans-serif', 'color:#fff', 'background:rgba(20,30,45,.92)',
			'border-radius:8px', 'padding:8px 12px', 'pointer-events:none', 'box-shadow:0 2px 10px rgba(0,0,0,.35)',
		].join(';');
		document.documentElement.appendChild(box);
		render();
	};

	const secondsText = (ms) => Math.max(Math.ceil(ms / 1000), 0);

	const render = () => {
		if (box === null) {
			return;
		}
		box.style.display = state.hidden ? 'none' : 'block';
		const idleMs = Date.now() - state.lastBeat;
		const limit = state.idleLimitMs;
		const lines = [];
		lines.push(line([strong('Arturito'), ' · ' + state.scenario]));
		lines.push(line([state.alias + ' · ' + state.step]));
		if (limit > 0 && state.suspended === false && idleMs > limit) {
			const remaining = state.countdownMs - (idleMs - limit);
			box.style.background = 'rgba(160,30,30,.95)';
			const stalled = strong('Sin avance desde hace ' + secondsText(idleMs) + ' s.');
			if (remaining > 0) {
				lines.push(line([stalled, ' Se cierra el navegador por inactividad en ' + secondsText(remaining) + ' s.']));
			} else {
				lines.push(line([stalled, ' Cerrando por inactividad…']));
			}
		} else {
			box.style.background = 'rgba(20,30,45,.92)';
			if (limit > 0 && state.suspended === false) {
				const idleLine = line(['Inactividad: ' + secondsText(idleMs) + ' s de ' + secondsText(limit) + ' s']);
				idleLine.style.opacity = '.7';
				lines.push(idleLine);
			}
		}
		box.replaceChildren(...lines);
	};

	// Se arma con nodos y textContent: la página puede exigir Trusted Types, que bloquea innerHTML.
	const strong = (text) => {
		const element = document.createElement('strong');
		element.textContent = text;
		return element;
	};

	const line = (parts) => {
		const element = document.createElement('div');
		element.append(...parts);
		return element;
	};

	window.__arturitoHud = {
		beat(alias, step) {
			state.alias = alias;
			state.step = step;
			state.lastBeat = Date.now();
			save();
			render();
		},
		suspend(isSuspended) {
			state.suspended = isSuspended;
			state.lastBeat = Date.now();
			save();
			render();
		},
		hide() {
			state.hidden = true;
			render();
		},
		show() {
			state.hidden = false;
			render();
		},
		state() {
			return Object.assign({}, state);
		},
	};

	if (document.readyState === 'loading') {
		document.addEventListener('DOMContentLoaded', build);
	} else {
		build();
	}
	setInterval(render, 500);
})();
