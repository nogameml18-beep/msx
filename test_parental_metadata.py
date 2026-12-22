"""Parental labels are explicit provider metadata, never an IMDb or title guess."""
import unittest
from parental_categories import adult_category, adult_metadata


class ParentalMetadataTests(unittest.TestCase):
    def test_explicit_adult_flags(self):
        for row in (
            {'is_adult': 1}, {'is_adult': '1'}, {'adult': True}, {'adult':'sim'},
            {'tvg-adult':'true'}, {'adult_content':'yes'}, {'is-adult':'ADULTO'},
            {'info': {'is_adult':'1'}}):
            with self.subTest(row=row):
                self.assertTrue(adult_metadata(row))
        for row in ({'is_adult': 0}, {'is_adult': '0'}, {'adult':False},
                    {'adult':'false'}, {'adult_content':'no'}, {'adult': '12'},
                    {'is_adult': 'unknown'}, {'is_adult': 2}):
            with self.subTest(row=row):
                self.assertFalse(adult_metadata(row))

    def test_certificates_not_generic_movie_scores(self):
        for key,value in (
            ('age_rating',18), ('content_rating','18+'), ('tvg-rating','+18'),
            ('parental_rating','18 anos'), ('certification','NC-17'),
            ('content_rating','TV-MA'), ('classificacao','BR-18'),
            ('mpaa_rating','R18'), ('content_rating','BBFC 18'),
            ('movie_data',{'is_adult':True}), ('info',{'parental_rating':'+18'})):
            with self.subTest(key=key,value=value):
                self.assertTrue(adult_metadata({key:value}))
        for row in ({'rating': 9.8}, {'rating':18}, {'rating_5based':5},
                    {'title':'Uma comédia adulta'}, {'name':'Filme 18'},
                    {'description':'Adultos e crianças'}, {'age_rating':16},
                    {'content_rating':'TV-14'}, {'certification':'PG-13'},
                    {'content_rating':'2026-12-18'}, {'year':2018},
                    {'info':{'rating':'18'}}):
            with self.subTest(row=row):
                self.assertFalse(adult_metadata(row))

    def test_empty_malformed_and_categorical_metadata(self):
        for row in (None,[],{},'18+', {'age_rating':True},
                    {'content_rating':{'age':18}}, {'is_adult':[]},
                    {'info':{'age_rating':'x'*10000}}):
            self.assertFalse(adult_metadata(row))
        for label in ('Adultos +18','[18]','VOD [18]','Classificação 18','18 anos','VOD | 18 anos'):
            self.assertTrue(adult_category(label),label)
        self.assertFalse(adult_category('Premiere 18 HD'))

if __name__=='__main__':unittest.main()
