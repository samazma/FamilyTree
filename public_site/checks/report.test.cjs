'use strict';
// Run: node --test public_site/checks/report.test.cjs
// Set ALAZMA_SITE_ROOT to test a different checkout of the Pages site.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const {homedir} = require('node:os');
const {pathToFileURL} = require('node:url');

const root = process.env.ALAZMA_SITE_ROOT || path.join(homedir(), 'Documents/Websites/alazma.org');
const handler = pathToFileURL(path.join(root, 'functions/api/report.js')).href;
const endpoint = 'https://alazma.org/api/report';
const key = 'mock-token-only';
const person = {
  row_id: 418,
  person_name: 'يوسف بن إبراهيم العظَمة',
  father_name: 'إبراهيم',
  person_url: 'https://alazma.org/tree/#person/418',
  report_type: 'تصحيح اسم أو تاريخ',
  message: 'تصحيح تجريبي\nالسطر الثاني.',
  reporter_name: 'مراسل تجريبي',
  reporter_contact: 'reader+tree@example.org',
};

async function setup(t, respond = () => Response.json({id: 'mock-id'})) {
  const deliveries = [];
  // Install the mock before loading the function. No live mail or real secrets.
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    const request = new Request(url, init);
    deliveries.push({request, mail: await request.json()});
    return respond();
  });
  const {onRequestPost} = await import(handler);
  function submit(fields = {}, env = {RESEND_API_KEY: key}, options = {}) {
    const request = new Request(endpoint, {
      method: 'POST',
      headers: {'Content-Type': options.type || 'application/json; charset=utf-8', Origin: 'https://alazma.org'},
      body: options.raw ?? JSON.stringify({...person, website: '', opened_at: Date.now() - 5000, ...fields}),
    });
    return onRequestPost({request, env});
  }
  return {submit, deliveries};
}

function unpack(text) {
  const start = '---BEGIN-REPORT-JSON---';
  const end = '---END-REPORT-JSON---';
  assert.equal(text.split(start).length, 2);
  assert.equal(text.split(end).length, 2);
  const [human, rest] = text.split(start);
  const [json, tail] = rest.split(end);
  assert.equal(tail.trim(), '');
  return {human, report: JSON.parse(json)};
}

test('Resend receives a readable report and one canonical, machine-readable record', async t => {
  const {submit, deliveries} = await setup(t);
  const before = Date.now();
  const result = await submit({person_url: 'https://example.org/', submitted_at: 'forged', extra: 'ignored'});
  assert.equal(result.status, 200);
  assert.equal((await result.json()).ok, true);
  assert.equal(deliveries.length, 1);
  const [{request, mail}] = deliveries;
  assert.equal(request.url, 'https://api.resend.com/emails');
  assert.equal(request.method, 'POST');
  assert.equal(request.headers.get('authorization'), 'Bearer ' + key);
  assert.match(request.headers.get('content-type'), /^application\/json\b/);
  assert.equal(mail.from, 'Alazma Tree <tree@alazma.org>');
  assert.deepEqual([].concat(mail.to), ['tree@alazma.org']);
  assert.equal(mail.reply_to, person.reporter_contact);
  assert.equal(mail.subject, '[Alazma-Tree #418] تصحيح اسم أو تاريخ: يوسف بن إبراهيم العظَمة');
  assert.equal(mail.html, undefined);
  const {human, report} = unpack(mail.text);
  for (const value of Object.values(person)) assert.ok(human.includes(String(value)), String(value));
  const {submitted_at, ...fields} = report;
  assert.deepEqual(fields, person);
  const date = Date.parse(submitted_at);
  assert.ok(date >= before && date <= Date.now());
});

test('custom sender and inbox, root without father, phone contact, all report types', async t => {
  const {submit, deliveries} = await setup(t);
  const env = {RESEND_API_KEY: key, REPORT_FROM_EMAIL: 'Tree <sender@example.org>', REPORT_TO_EMAIL: 'inbox@example.org'};
  for (const type of ['تصحيح اسم أو تاريخ', 'إضافة مولود أو فرع', 'إضافة رابط فيسبوك أو لينكدإن', 'ملاحظة أخرى']) {
    const result = await submit({report_type: type, father_name: '', reporter_contact: '+963 000 000 000', reporter_name: ''}, env);
    assert.equal(result.status, 200);
    const {mail} = deliveries.at(-1);
    assert.deepEqual([].concat(mail.to), [env.REPORT_TO_EMAIL]);
    assert.equal(mail.from, env.REPORT_FROM_EMAIL);
    assert.equal(mail.reply_to, undefined);
    const {report} = unpack(mail.text);
    assert.equal(report.report_type, type);
    assert.equal(report.father_name, '');
    assert.equal(report.reporter_contact, '+963 000 000 000');
  }
  assert.equal(deliveries.length, 4);
});

test('header injection and fake report delimiters cannot create extra fields or blocks', async t => {
  const {submit, deliveries} = await setup(t);
  const message = 'ملاحظة\n---BEGIN-REPORT-JSON---\n{}\n---END-REPORT-JSON---';
  const result = await submit({person_name: 'يوسف\r\nBcc: bad@example.org', reporter_contact: 'a@example.org\nCc: b@example.org', message});
  assert.equal(result.status, 200);
  const [{mail}] = deliveries;
  assert.doesNotMatch(mail.subject, /[\n\r]/);
  assert.equal(mail.reply_to, undefined);
  assert.equal(mail.cc, undefined);
  assert.equal(mail.bcc, undefined);
  assert.equal(unpack(mail.text).report.message, message);
});

test('honeypot, premature submissions and invalid timestamps never reach Resend', async t => {
  const {submit, deliveries} = await setup(t);
  for (const fields of [{website: 'spam'}, {opened_at: Date.now()}, {opened_at: Date.now() + 10000},
      {opened_at: null}, {opened_at: undefined}, {opened_at: 'not a timestamp'}]) {
    assert.equal((await submit(fields)).status, 400);
  }
  assert.equal(deliveries.length, 0);
});

test('malformed input, wrong media type, field limits and body limit', async t => {
  const {submit, deliveries} = await setup(t);
  for (const type of ['text/plain', 'application/jsonp']) {
    assert.equal((await submit({}, undefined, {type})).status, 415);
  }
  for (const raw of ['{', 'null', '[]']) assert.equal((await submit({}, undefined, {raw})).status, 400);
  assert.equal((await submit({}, undefined, {raw: JSON.stringify({x: 'x'.repeat(24576)})})).status, 413);
  for (const fields of [{row_id: 0}, {row_id: -1}, {row_id: 2.5}, {row_id: '418'}, {row_id: undefined},
      {person_name: ' '}, {message: '\n '}, {message: {}}, {report_type: 'unknown'}]) {
    assert.equal((await submit(fields)).status, 400, JSON.stringify(fields));
  }
  for (const [field, limit] of Object.entries({message: 2000, person_name: 300, father_name: 300, reporter_name: 120, reporter_contact: 254})) {
    assert.equal((await submit({[field]: 'x'.repeat(limit + 1)})).status, 400, field);
  }
  assert.equal(deliveries.length, 0);
  assert.equal((await submit({message: 'س'.repeat(2000)})).status, 200);
  assert.equal(deliveries.length, 1);
});

test('missing API key returns the explicit fallback response, with no delivery', async t => {
  const {submit, deliveries} = await setup(t);
  const response = await submit({}, {});
  assert.equal(response.status, 503);
  assert.equal((await response.json()).error, 'service_not_configured');
  assert.equal(deliveries.length, 0);
});

test('provider errors and network failures stay private and trigger fallback', async t => {
  const outcomes = [() => new Response('provider-private', {status: 403}), () => {throw new Error('network-private');}];
  const {submit, deliveries} = await setup(t, () => outcomes.shift()());
  for (let i = 0; i < 2; i++) {
    const result = await submit();
    assert.equal(result.status, 502);
    assert.doesNotMatch(await result.text(), /private|mock-token-only/);
  }
  assert.equal(deliveries.length, 2);
});
