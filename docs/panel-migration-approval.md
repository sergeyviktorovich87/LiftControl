# Owner-approved database updates from Settings

The ordinary server owner update flow is unchanged. Choose **Проверить обновления**, then **Установить обновление**. Only if the verified release changes migrations will a compatible host show **Подтвердить изменение базы**. Verify the displayed version and confirm explicitly. Cancel closes the prompt without submitting. The approval is for one installation attempt, expires after five minutes, and on a changed release a fresh check and explicit approval are required.

The bridge revalidates the target, tag commit, archive fingerprint, current installed version and migration set under the existing host lock. It consumes requests before attempting installation. Backup, migration and rollback checks remain the existing installer's responsibility. This does not enable migration execution in the unattended timer.

On upgraded hosts with the existing timer unit, the installer normally upgrades the host bridge as part of deployment. If the previous bridge reports the terminal-only status, install the first supporting release through the existing verified administrator CLI process; do not broaden update policy purely to bootstrap the UI. Older or absent bridges never show the confirmation button.
