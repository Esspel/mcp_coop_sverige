// Fake MCP-App host for visual verification only (temp harness, not shipped).
// Answers ui/initialize, then pushes toolinput/toolresult/hostcontext
// messages in the shape @modelcontextprotocol/ext-apps expects.
(function () {
  const recipes = [
    { id: 1, external_id: 'r1', name: 'Krämig laxgratäng med dill', description: 'En krämig gratäng med lax, dill och citron som passar både vardag och helg.', image: '', rating: 4.6, number_of_votes: 128, cooking_time_minutes: 35, difficulty: 'Mellan', servings: 4, categories: ['Middag', 'Lax'] },
    { id: 2, external_id: 'r2', name: 'Vegetarisk tacos med bönor', description: 'Fylliga tacos med svarta bönor, majs och avokado. Snabbt och gott.', rating: 4.2, number_of_votes: 87, cooking_time_minutes: 20, difficulty: 'Lätt', servings: 4, categories: ['Vegetariskt'] },
    { id: 3, external_id: 'r3', name: 'Klassisk köttbullar i gräddsås', description: 'Hemlagade köttbullar med pressgurka och potatismos.', rating: 4.8, number_of_votes: 240, cooking_time_minutes: 50, difficulty: 'Mellan', servings: 6, categories: ['Klassiker', 'Middag'] },
    { id: 4, external_id: 'r4', name: 'Sallad med quinoa och fetaost', description: 'Fräsch sallad med quinoa, fetaost, granatäpple och citron.', rating: 4.4, number_of_votes: 63, cooking_time_minutes: 25, difficulty: 'Lätt', servings: 2, categories: ['Lunch', 'Vegetariskt'] },
  ];
  const detail = {
    ...recipes[0],
    ingredients: [
      { name: 'laxfilé', quantity_min: 600, unit: 'g' },
      { name: 'grädde', quantity_min: 2.5, unit: 'dl' },
      { name: 'dill', quantity_min: 1, unit: 'knippa' },
      { name: 'citron', quantity_min: 1, unit: 'st' },
      { name: 'smör', quantity_min: null, preparation: 'eller olja till stekning' },
      { name: 'salt', quantity_min: null },
    ],
    instructions: ['Sätt ugnen på 200 grader.', 'Lägg laxen i en ugnsform och salta.', 'Häll över grädde och strö dill.', 'Grädda i 20 minuter tills laxen är klar.'],
    nutrition: { protein_gram: 32, carb_gram: 4, fat_gram: 28, calories_per_serving: 460 },
    prep_time_minutes: 10, total_time: undefined,
  };
  const compare = { recipes: recipes.slice(0, 3), comparison: { common: { Portioner: 4 }, differences: { Tid: { r1: '35 min', r2: '20 min', r3: '50 min' } } } };

  const send = (msg) => { console.log('[stub-tx]', JSON.stringify(msg).slice(0,220)); window.postMessage(msg, '*'); };
  const tool = new URLSearchParams(location.search).get('tool') || 'search_recipes';
  const theme = new URLSearchParams(location.search).get('theme') || 'light';

  window.addEventListener('message', (ev) => {
    const m = ev.data; console.log('[stub-rx]', JSON.stringify(m).slice(0,220));
    if (!m || m.jsonrpc !== '2.0' || !m.method) return;
    if (m.method === 'ui/initialize') {
      send({ jsonrpc: '2.0', id: m.id, result: { protocolVersion: '2026-01-26', hostInfo: { name: 'stub-host', version: '0.1' }, hostCapabilities: {}, hostContext: { theme } } });
      setTimeout(() => {
        send({ jsonrpc: '2.0', method: 'ui/notifications/host-context-changed', params: { theme, toolInfo: { tool: { name: tool, description: 'stub', inputSchema: { type: 'object' } } } } });
        send({ jsonrpc: '2.0', method: 'ui/notifications/tool-input', params: { arguments: tool === 'search_recipes' ? { query: 'lax' } : tool === 'get_recipe' ? { recipe_id: 'r1' } : { recipe_ids: ['r1', 'r2'] } } });
        const payload = tool === 'search_recipes' ? { recipes, total: 4, filtered_count: 4 } : tool === 'get_recipe' ? detail : compare;
        send({ jsonrpc: '2.0', method: 'ui/notifications/tool-result', params: { structuredContent: payload, content: [{ type: 'text', text: JSON.stringify(payload) }] } });
      }, 400);
    }
    if (m.method === 'tools/call') {
      const name = m.params?.name;
      const args = m.params?.arguments || {};
      (window.__calls = window.__calls || []).push({ name, args });
      let searchPayload = { recipes, total: 4, filtered_count: 4 };
      if (name === 'search_recipes') {
        let list = recipes.slice();
        if (args.category) list = list.filter((r) => (r.categories || []).includes(args.category));
        if (args.sort_by === 'rating') list.sort((a, b) => b.rating - a.rating);
        if (args.sort_by === 'cooking_time') list.sort((a, b) => a.cooking_time_minutes - b.cooking_time_minutes);
        if (args.sort_by === 'name') list.sort((a, b) => a.name.localeCompare(b.name, 'sv'));
        searchPayload = { recipes: list, total: list.length, filtered_count: list.length };
      }
      const payload =
        name === 'search_recipes' ? searchPayload :
        name === 'get_recipe' || name === 'scale_recipe' ? detail :
        name === 'compare_recipes' ? compare :
        name === 'get_recipe_filters' ? { categories: ['Middag', 'Vegetariskt'], meal_types: ['Middag', 'Lunch'], difficulties: ['Lätt', 'Mellan'], special_diets: ['Vegetariskt'] } :
        name === 'get_recipe_categories' ? { categories: ['Middag', 'Vegetariskt', 'Lunch'] } : {};
      send({ jsonrpc: '2.0', id: m.id, result: { structuredContent: payload, content: [{ type: 'text', text: JSON.stringify(payload) }] } });
    }
  });
})();
