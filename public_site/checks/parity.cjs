'use strict';

// Python supplies the same UTF-8 data it checks. Load the exported code by path.
const { once } = require('node:events');
const { readFileSync } = require('node:fs');
const FamilyTree = require(process.argv[2]);
const data = JSON.parse(readFileSync(0, 'utf8'));
const id = person => person.row_id;
const ids = data.people.map(id);
const tree = FamilyTree(data);

async function write(row) {
  if (!process.stdout.write(JSON.stringify(row) + '\n')) {
    await once(process.stdout, 'drain');
  }
}

async function run() {
  await write(tree.generations);
  for (const first of ids) {
    const generation = tree.generation(first);
    if (generation !== null && !Number.isSafeInteger(generation)) {
      throw new Error('Invalid generation for ID ' + first);
    }
    // Retain only one row of the ordered-pair matrix at a time.
    const pairs = ids.map(second => {
      const result = tree.kinship(first, second);
      return [second, result === null ? null :
        [id(result.ancestor), result.a.map(id), result.b.map(id)]];
    });
    await write([first, generation, tree.path(first).map(id), pairs]);
  }
}

run().catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
