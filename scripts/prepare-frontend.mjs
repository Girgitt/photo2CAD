import {mkdirSync,copyFileSync} from 'node:fs';
mkdirSync('frontend/vendor',{recursive:true});
for(const pkg of ['react','react-dom']) copyFileSync(`node_modules/${pkg}/umd/${pkg}.production.min.js`,`frontend/vendor/${pkg}.js`);
