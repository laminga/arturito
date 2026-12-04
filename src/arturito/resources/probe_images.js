// Consulta cada imagen que no cargó para saber qué respondió el servidor (la causa no se ve en el navegador).
// Un error de red también es un dato del informe: se devuelve como tal, no se oculta.
async (sources) => {
	const results = [];
	for (const source of sources) {
		const outcome = { src: source, status: 0, contentType: '', bytes: 0, error: '' };
		await fetch(source, { credentials: 'include', cache: 'no-store' })
			.then(async (response) => {
				outcome.status = response.status;
				outcome.contentType = response.headers.get('content-type') || '';
				outcome.bytes = (await response.arrayBuffer()).byteLength;
			})
			.catch((error) => {
				outcome.error = String(error);
			});
		results.push(outcome);
	}
	return results;
}
