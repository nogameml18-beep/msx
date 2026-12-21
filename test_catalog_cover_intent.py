from unittest import TestCase
from unittest.mock import patch

from artwork_thumbs import ArtworkFailure, ArtworkThumbs, PREFIX
import movie_details as metadata


class ArtworkProviderIntentTests(TestCase):
    def test_provider_labels_and_release_year_without_changing_numeric_titles(self):
        prepared='[CINE AÇÃO] [DUB.] [L.] (B) Blade Runner 2049 - 2017 4K FHD SD'
        self.assertEqual(metadata.lookup_title(prepared),'blade runner 2049')
        self.assertEqual(metadata.lookup_title('Blade Runner 2049'),'blade runner 2049')
        self.assertEqual(metadata.lookup_title('1917'),'1917')
        self.assertEqual(metadata.lookup_title('Ray Gunn 2026','2026'),'ray gunn')
        self.assertEqual(metadata.known_year({'name':prepared}),'2017')

    def test_tmdb_queries_use_the_clean_title_and_known_year(self):
        svc=metadata.Metadata()
        with patch.object(svc,'_request',return_value={'results':[]}) as rq:
            svc.poster('[CINE] Astro (B) [DUB.] [L.] - 2025 4K','2025')
            self.assertEqual(rq.call_args.args[1]['query'],'astro')
            self.assertEqual(rq.call_args.args[1]['year'],'2025')

    def test_artwork_failures_cached_briefly_but_never_across_list_revisions(self):
        now=[10]
        calls=[]
        def fetch(_):
            calls.append(1)
            raise ArtworkFailure(404 if len(calls)==1 else 502)
        cache=ArtworkThumbs(clock=lambda:now[0],fetch=fetch)
        url='http://covers.example.org:8080/a.webp?signature=internal'
        def grab(revision):
            path=cache.issue(url,('d','o',revision))
            return cache.render_status(cache.grant(path.removeprefix(PREFIX)))
        self.assertEqual(grab('r1'),(404,None))
        self.assertEqual(grab('r1'),(404,None))
        self.assertEqual(len(calls),1)
        self.assertEqual(grab('r2'),(502,None))
        self.assertEqual(len(calls),2)
        now[0]+=15
        self.assertEqual(grab('r1'),(502,None))
        self.assertEqual(len(calls),3)
