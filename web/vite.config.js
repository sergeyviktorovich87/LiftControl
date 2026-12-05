import {defineConfig} from 'vite';
import appearanceCss from './tool/appearance-css.mjs';
export default defineConfig({css:{postcss:{plugins:[appearanceCss()]}}});
