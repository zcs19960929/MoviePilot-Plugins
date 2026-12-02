import {defineConfig} from "vite";
import vue from "@vitejs/plugin-vue";
import federation from "@originjs/vite-plugin-federation";
import {resolve} from "node:path";
import {fileURLToPath} from "node:url";

const outputDir = resolve(
    fileURLToPath(new URL(".", import.meta.url)),
    // 本仓库为 v3 布局：构建产物直接写入 plugins.v3/cloudsubscribe/dist/assets
    "../../plugins.v3/cloudsubscribe/dist/assets",
);

export default defineConfig({
    base: "./",
    plugins: [
        vue(),
        federation({
            name: "cloudsubscribe",
            filename: "remoteEntry.js",
            exposes: {
                "./Page": "./src/components/Page.vue",
                "./Config": "./src/components/Config.vue",
                "./Dashboard": "./src/components/Dashboard.vue",
                "./AppPage": "./src/components/AppPage.vue",
                "./AppPageResource": "./src/components/AppPageResource.vue",
            },
            shared: {
                // generate 必须开启：关闭时 vuetify 会被解析成构建机的
                // /node_modules/.vite/deps 预构建路径，部署后 404。
                // importShared 优先消费宿主提供的 vue/vuetify，保持单实例。
                vue: {requiredVersion: false},
                vuetify: {requiredVersion: false, singleton: true},
                "vuetify/styles": {
                    requiredVersion: false,
                    singleton: true,
                },
            },
            format: "esm",
        }),
    ],
    build: {
        target: "esnext",
        minify: "esbuild",
        cssCodeSplit: true,
        emptyOutDir: true,
        outDir: outputDir,
        assetsDir: "",
    },
});
