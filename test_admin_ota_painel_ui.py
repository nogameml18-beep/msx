"""Focused checks for the admin-only Atualizações (OTA) tab.

Contract: docs/ota-painel-admin.md — GET/POST /api/admin/android-ota
(backend in android_ota_publications.py). Backend behavior itself is
covered by test_android_ota_publications.py.
"""
import unittest

from admin_v2_page import BODY, SCRIPT, STYLE, render


class AdminOtaPainelUi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = render()

    def test_nav_item_admin_only_and_hidden_by_default(self):
        self.assertIn('data-nav="updates"', BODY)
        self.assertIn('data-admin-only hidden', BODY)
        self.assertIn('Atualizações', BODY)
        # draw() reveals it only for admins and bounces resellers home.
        self.assertIn("b.hidden=account?.role!=='admin'", SCRIPT)
        self.assertIn("if(page==='updates'&&account?.role!=='admin')page='home'", SCRIPT)
        self.assertIn("if(next==='updates'&&account?.role!=='admin')next='home'", SCRIPT)

    def test_route_deep_link_without_new_backend_path(self):
        self.assertIn("if(view==='updates')return{page:'updates'}", SCRIPT)
        self.assertIn("if(state.page==='updates')return '/admin?view=updates'", SCRIPT)
        self.assertIn("updates:'Atualizações'", SCRIPT)
        self.assertIn("if(page==='updates')drawUpdates(epoch)", SCRIPT)

    def test_consumes_documented_admin_api(self):
        for call in (
            "api('android-ota')",
            "api('android-ota',{action:'publish'",
            "action:'unpublish',id:release.id",
            "action:'rollback',id:release.id",
            "action:'rollout',id:release.id",
            "rolloutPercent:percent,resellerGroupIds",
            "otaNormalize(data)",
            "envOverride",
            "Override manual do ambiente ativo",
            "data-ota-action",
            "otaButton(b)",
        ):
            self.assertIn(call, SCRIPT)
        self.assertNotIn("ota/releases", SCRIPT)

    def test_channels_publish_unpublish_history_rollback(self):
        for text in (
            "otaChannelCard('stable')",
            "otaChannelCard('preview')",
            "CANAL ",
            "Publicar atualização",
            "Despublicar",
            "Ajustar liberação",
            "Versões e rollback",
            "Voltar para esta versão (rollback)",
            "Registro de ações",
            "o Android não faz downgrade",
            "Nenhuma versão publicada neste canal",
        ):
            self.assertIn(text, SCRIPT)

    def test_form_fields_and_validation_messages(self):
        for text in (
            'id="otaChannel"',
            'id="otaPackageName"',
            "Pacote (packageName) inválido",
            "Canal prévia exige pacote de prévia",
            'id="otaSignatureSha256"',
            "field('otaVersionName'",
            "field('otaVersionCode'",
            'id="otaApkUrl"',
            'id="otaSha256"',
            "field('otaSizeBytes'",
            'id="otaNotes"',
            "Notas da versão (obrigatório)",
            'id="otaMandatory"',
            "Atualização obrigatória",
            "URL do APK deve ser HTTPS válida",
            "SHA-256 obrigatório: informe os 64 caracteres",
            "Tamanho do APK obrigatório",
            "versionCode precisa ser maior",
            "use o rollback no histórico",
            "Publicar agora",
        ):
            self.assertIn(text, SCRIPT)

    def test_rollout_percent_and_resellers(self):
        for text in (
            'name="otaRolloutMode" value="all"',
            'name="otaRolloutMode" value="percent"',
            'name="otaRolloutMode" value="resellers"',
            'id="otaPercent"',
            'id="otaPercentRange"',
            "data-ota-reseller",
            "Liberação gradual: ",
            "Somente revendas: ",
            "Percentual de liberação deve ser um inteiro entre 1 e 100",
            "Selecione pelo menos uma revenda",
            "otaValidateRollout",
        ):
            self.assertIn(text, SCRIPT)

    def test_error_state_retry_and_escaping(self):
        self.assertIn('id="otaRetry"', SCRIPT)
        self.assertIn("Tentar novamente", SCRIPT)
        self.assertIn("Acesso restrito ao administrador.", SCRIPT)
        # Server data is always escaped before innerHTML.
        self.assertIn("esc(current.notes)", SCRIPT)
        self.assertIn("esc(release.notes)", SCRIPT)
        self.assertIn("esc(current.sha256||'—')", SCRIPT)

    def test_premium_responsive_style(self):
        for selector in (".otaChannels", ".otaChannel", ".otaVersion",
                         ".otaFormGrid", ".otaRolloutModes", ".otaResellers",
                         ".otaRelease", ".otaConfirmFacts"):
            self.assertIn(selector, STYLE)
        self.assertIn('@media(max-width:700px){.otaFormGrid', STYLE)
        self.assertIn('.otaChannel[data-channel="preview"]', STYLE)

    def test_contract_doc_exists(self):
        with open("docs/ota-painel-admin.md", encoding="utf-8") as fh:
            doc = fh.read()
        for text in ("GET /api/admin/android-ota",
                     "POST /api/admin/android-ota",
                     "publish", "unpublish", "rollout", "rollback",
                     "403", "envOverride", "sha256", "packageName"):
            self.assertIn(text, doc)


if __name__ == "__main__":
    unittest.main()
