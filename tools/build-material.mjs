import { writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { materialThemeStyles } from './material-theme.mjs';

const [directory] = process.argv.slice(2);
if (process.argv.length !== 3 || !directory) {
    throw new Error('Usage: node tools/build-material.mjs <output-directory>');
}
const root = fileURLToPath(new URL('..', import.meta.url));
const styles = await materialThemeStyles(root, directory);
await writeFile(join(directory, 'material-theme.css'), styles);
