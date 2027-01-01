const path = require("path");

const createConfig = require("@nicxe/semantic-release-config");
const sharedOptions = {
  componentDir: "custom_components/rain_radar",
  manifestPath: "custom_components/rain_radar/manifest.json",
  projectName: "Rain Radar",
  repoSlug: "Nicxe/home-assistant-rain-radar",
  notifyIssues: false,
  assets: [
    {
      path: "custom_components/rain_radar.zip",
      label: "rain_radar.zip"
    }
  ]
};
const config = createConfig(sharedOptions);
const notes = "@semantic-release/release-notes-generator";
const index = config.plugins.findIndex(([name]) => name === notes);
if (index < 0) throw new Error("Missing release notes generator");
config.plugins[index] = ["./.github/scripts/release-notes.cjs", {
  repo: sharedOptions.repoSlug,
  // Exclusive boundary for the compact format across beta and stable releases.
  since: "ba28d76701d3c05633ef865b9c6bd41d47e7a368",
  locales: { "the integration": "custom_components/rain_radar/translations" },
  createOptions: compactNotes => createConfig({ ...sharedOptions, compactNotes })
    .plugins.find(([name]) => name === notes)[1]
}];

const githubPlugin = config.plugins.find(
  (plugin) => Array.isArray(plugin) && plugin[0] === "@semantic-release/github"
);

const execPlugin = config.plugins.find(
  (plugin) => Array.isArray(plugin) && plugin[0] === "@semantic-release/exec"
);

if (githubPlugin?.[1]) {
  githubPlugin[1].successCommentCondition = false;
}

if (execPlugin?.[1]) {
  const sharedConfigDir = path.dirname(
    require.resolve("@nicxe/semantic-release-config/package.json")
  );
  const updateManifestScript = path.join(
    sharedConfigDir,
    ".release",
    "update-manifest-version.js"
  );

  execPlugin[1].prepareCmd = [
    `node ${JSON.stringify(updateManifestScript)} --file "custom_components/rain_radar/manifest.json" --version "\${nextRelease.version}"`,
    "&& ./scripts/build-release-zip.sh"
  ].join(" ");
}

module.exports = config;
