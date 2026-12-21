import { fileURLToPath } from 'node:url'
import { apply as applyFilesystem } from '@deepseek-ai/dsh-skill-filesystem'

export const name = 'biomedical-literature-ppt'
export const inject = ['skills']

// The host-owned filesystem provider handles sandbox trust, watching and
// Cordis disposal. Disabling this plugin unregisters this provider.
// Never also install a standalone copy in a default skill root: it would
// stay discoverable after the plugin was disabled.
export function apply(ctx) {
  applyFilesystem(ctx, {
    providerName: 'biomedical-literature-ppt-bundle',
    includeDefaultRoots: false,
    bundledSkillDir: fileURLToPath(new URL('./skills/', import.meta.url)),
  })
}
