const { readFileSync } = require('node:fs');
const { resolve } = require('node:path');
const { parseEnv } = require('node:util');

// The browser and HTTP checks must use the same deployment and account file.
const target = process.env.BI_TARGET ?? 'local';
if (!['local', 'production'].includes(target)) throw Error('BI_TARGET must be local or production.');
const production = target === 'production';
const file = production ? '../.env.production' : '.env.local';
const readConfig = () => parseEnv(readFileSync(resolve(__dirname, '..', file), 'utf8'));

const port = production
  ? process.env.MERIDIAN_PORT || readConfig().MERIDIAN_PORT || '3000'
  : process.env.PORT || '3000';
if (!/^[1-9]\d{0,4}$/.test(port) || Number(port) > 65535)
  throw Error(production ? 'Invalid MERIDIAN_PORT.' : 'Invalid PORT.');
exports.origin = 'http://127.0.0.1:' + port;
exports.production = production;

exports.passwordFor = function passwordFor(username) {
  const password = readConfig()['BI_PASSWORD_' + username.toUpperCase()];
  if (!password) throw Error('Missing ' + username + ' password in ' + file);
  return password;
};
