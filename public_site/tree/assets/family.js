'use strict';

function FamilyTree(data) {
  const people = data.people.slice();
  const byId = new Map(people.map(p => [p.row_id, p]));
  const byFather = new Map();

  for (const p of people) {
    if (!byId.has(p.father_id)) continue;
    if (!byFather.has(p.father_id)) byFather.set(p.father_id, []);
    byFather.get(p.father_id).push(p);
  }

  const get = id => byId.get(id);
  const father = id => get(get(id)?.father_id);
  const children = id => byFather.get(id)?.slice() ?? [];
  const siblings = id => children(get(id)?.father_id).filter(p => p.row_id !== id);

  function path(id) {
    const line = [];
    const seen = new Set();
    for (let p = get(id); p && !seen.has(p.row_id); p = father(p.row_id)) {
      seen.add(p.row_id);
      line.push(p);
    }
    return line;
  }

  // Assign each relative once, walking both ways from the reference person.
  const levels = new Map();
  const queue = [];
  function enqueue(p, level) {
    if (!p || levels.has(p.row_id)) return;
    levels.set(p.row_id, level);
    queue.push(p.row_id);
  }
  enqueue(get(data.root_id), 1);
  for (const id of queue) {
    const level = levels.get(id);
    enqueue(father(id), level - 1);
    for (const child of children(id)) enqueue(child, level + 1);
  }
  const generation = id => levels.get(id) ?? null;
  const generations = [...new Set(levels.values())].sort((a, b) => a - b);

  function kinship(left, right) {
    const a = path(left);
    const b = path(right);
    let i = a.length - 1;
    let j = b.length - 1;
    if (i < 0 || j < 0 || a[i] !== b[j]) return null;

    // The last common person when walking down from the root is the nearest.
    while (i > 0 && j > 0 && a[i - 1] === b[j - 1]) {
      i--;
      j--;
    }
    return { ancestor: a[i], a: a.slice(0, i + 1), b: b.slice(0, j + 1) };
  }

  function normalize(value) {
    return String(value ?? '').normalize('NFKC')
      .replace(/[\p{M}\u0640\u061c\u200c-\u200f\u2066-\u2069]/gu, '')
      .replace(/[أإآٱ]/g, 'ا').replace(/ى/g, 'ي').replace(/ة/g, 'ه')
      .replace(/[٠-٩۰-۹]/g, d => String(d.charCodeAt(0) & 15))
      .replace(/\s+/g, ' ').trim();
  }

  // Keep source spelling for display, even when the name already has a surname.
  const names = new Map();
  for (const p of people) {
    const name = (p.name ?? '').trim();
    const surname = (p.family_name ?? '').trim();
    const fullName = normalize(name);
    const family = normalize(surname);
    const hasFamily = family && (fullName === family || fullName.endsWith(' ' + family));
    const display = hasFamily ? name : [name, surname].filter(Boolean).join(' ');
    const given = hasFamily ? fullName.slice(0, -family.length).trim() : fullName;
    names.set(p.row_id, { display, given, family, full: normalize(display) });
  }
  const label = id => names.get(id)?.display ?? '';

  const index = people.map(p => {
    const line = path(p.row_id).map(x => names.get(x.row_id).given).join(' ');
    return { p, ...names.get(p.row_id), line: line.replace(/ /g, '') };
  });

  function search(input) {
    const raw = normalize(input);
    if (!raw) return people.slice();
    if (/^\d+$/.test(raw)) {
      const match = get(Number(raw));
      return match ? [match] : [];
    }
    const query = raw.split(' ').filter(w => !/^(بن|ابن|بنت|ابنه|ابنت)$/.test(w)).join(' ');
    if (!query) return [];
    const compact = query.replace(/ /g, '');
    const split = query.lastIndexOf(' ');
    const stem = split < 0 ? '' : query.slice(0, split).replace(/ /g, '');
    const last = query.slice(split + 1);
    const results = [];
    for (const { p, given, family, full, line } of index) {
      let rank;
      if (query === given || query === full) rank = 0;
      else if (full.startsWith(query)) rank = 1;
      else if (family.startsWith(query)) rank = 2;
      else if (full.includes(' ' + query)) rank = 3;
      else if (full.includes(query)) rank = 5;
      else {
        // Permit either spacing of compound names and a surname after any ancestor.
        const withFamily = stem && family.startsWith(last) && line.startsWith(stem);
        if (!line.startsWith(compact) && !withFamily) continue;
        rank = 4;
      }
      results.push({ p, rank });
    }
    return results.sort((a, b) => a.rank - b.rank).map(match => match.p);
  }

  return { people, get, label, father, children, siblings, path, generation, generations,
    kinship, search, normalize };
}

if (typeof window !== 'undefined') window.FamilyTree = FamilyTree;
if (typeof module !== 'undefined' && module.exports) module.exports = FamilyTree;
