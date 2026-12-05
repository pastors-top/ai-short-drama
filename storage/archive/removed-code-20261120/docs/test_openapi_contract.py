from pathlib import Path
import re
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[2]
DOC = yaml.safe_load((ROOT / 'docs/api/openapi.yaml').read_text(encoding='utf-8'))
METHOD = re.compile(r'@(Get|Post|Put|Delete|Patch)Mapping(?:\("([^"]*)"\))?\s*(?:@\w+(?:\([^\n]*?\))?\s*)*public\s+(.+?)\s+(\w+)\s*\((.*?)\)\s*(?:throws\s+[\w.,\s]+)?\{', re.S)

class ContractTest(unittest.TestCase):
    def test_controller_route_and_request_mapping(self):
        found = set()
        sources = list((ROOT / 'backend/src/main/java/com/pastors').rglob('*Controller.java'))
        self.assertTrue(sources, 'No controllers found in the active backend source tree')
        for src in sources:
            if 'integration' in src.parts: continue
            source = src.read_text(encoding='utf-8')
            # These annotations declare the same canonical path plus a trailing-slash alias,
            # and a multipart media constraint respectively.
            source = source.replace('@GetMapping({"","/"})', '@GetMapping("")')
            source = source.replace('@PostMapping(value="/references",consumes=MediaType.MULTIPART_FORM_DATA_VALUE)', '@PostMapping("/references")')
            source = source.replace('@PostMapping(value="/login",consumes="application/json")', '@PostMapping("/login")')
            base = re.search(r'@RequestMapping\("([^"]+)"\)', source)
            if not base: continue
            for match in METHOD.finditer(source):
                method = match.group(1).lower()
                path = base.group(1) + (match.group(2) or '')
                found.add((path, method))
                op = DOC['paths'][path][method]
                params = {(p['in'], p['name']): p for p in DOC['paths'][path].get('parameters', []) + op.get('parameters', [])}
                for name in re.findall(r'\{([^}]+)\}', path):
                    self.assertTrue(params['path', name]['required'], (path, name))
                signature = match.group(5)
                for param in re.finditer(r'@RequestParam(?:\(([^)]*)\))?\s+(\w+)\s+(\w+)', signature):
                    options, _, variable = param.groups()
                    options = options or ''
                    named = re.search(r'(?:name|value)\s*=\s*"([^"]+)"', options) or re.fullmatch(r'\s*"([^"]+)"\s*', options)
                    name = named.group(1) if named else variable
                    if 'multipart/form-data' in op.get('requestBody', {}).get('content', {}):
                        self.assertIn(name, op['requestBody']['content']['multipart/form-data']['schema']['properties'])
                        continue
                    self.assertIn(('query', name), params, (path, method))
                    self.assertEqual(params['query', name]['required'], not bool(re.search(r'required\s*=\s*false|defaultValue\s*=', options)))
                if '@RequestBody' in signature:
                    self.assertIn('requestBody', op, (path, method))
                    self.assertIn('schema', op['requestBody']['content']['application/json'])
        documented = {(p,m) for p,ops in DOC['paths'].items() for m in ops if m in ('get','post','put','patch','delete')}
        # The documentation resource is provided by the application, not a module controller.
        self.assertEqual(documented - {('/api/v1/openapi.yaml','get')}, found)

    def test_response_records_match_java_fields(self):
        schemas = DOC['components']['schemas']
        for name in ('Novel', 'NovelChapter', 'StoryBible', 'VisualAsset', 'Timeline',
                     'VoiceVersion', 'SubtitleVersion', 'Version', 'VideoGeneration'):
            matches = []
            for path in (ROOT / 'backend/src/main/java/com/pastors').rglob('*.java'):
                if 'integration' in path.parts: continue
                match = re.search(r'public\s+record\s+' + name + r'\s*\((.*?)\)\s*\{',
                                  path.read_text(encoding='utf-8'), re.S)
                if match: matches.append(match.group(1))
            self.assertEqual(len(matches), 1, name)
            fields = {part.strip().split()[-1] for part in matches[0].split(',')}
            self.assertEqual(fields, set(schemas[name]['properties']), name)

    def test_isolated_version_examples_against_schemas(self):
        # M6/M7 integration inputs and resulting record fields, without starting PostgreSQL.
        # These are schema checks, not a claim that HTTP serialization was exercised.
        ident = '00000000-0000-4000-8000-000000000001'
        schemas = DOC['components']['schemas']
        voice = {'id': ident, 'projectId': ident, 'characterId': ident,
                 'version': 1, 'parentId': None, 'voiceId': 'Huihui', 'settings': {}}
        subtitle = {'id': ident, 'projectId': ident, 'sceneId': ident, 'version': 1,
                    'parentId': None, 'cues': [{'start_ms': 10, 'end_ms': 800,
                    'text': '你好', 'speaker_id': ident}]}
        timeline = {'id': ident, 'projectId': ident, 'scriptId': ident, 'version': 1,
                    'parentId': None, 'snapshot': {'width': 160, 'height': 120,
                    'fps': 25, 'sample_rate': 48000, 'project_id': ident,
                    'timeline_version_id': ident, 'clips': [{'asset_id': ident,
                    'kind': 'VIDEO', 'source_in_ms': 0, 'source_out_ms': 2000,
                    'timeline_start_ms': 0}]}}
        def check(schema, value):
            if value is None:
                self.assertTrue(schema.get('nullable', False)); return
            kind = schema.get('type')
            if kind == 'object':
                self.assertIsInstance(value, dict)
                self.assertTrue(set(schema.get('required', [])).issubset(value))
                props = schema.get('properties', {})
                if schema.get('additionalProperties') is False:
                    self.assertTrue(set(value).issubset(props))
                if 'maxProperties' in schema: self.assertLessEqual(len(value), schema['maxProperties'])
                for name, item in value.items():
                    if name in props: check(props[name], item)
            elif kind == 'array':
                self.assertIsInstance(value, list)
                for item in value: check(schema['items'], item)
            elif kind == 'integer':
                self.assertIsInstance(value, int)
                if 'minimum' in schema: self.assertGreaterEqual(value, schema['minimum'])
                if 'maximum' in schema: self.assertLessEqual(value, schema['maximum'])
                if 'multipleOf' in schema: self.assertEqual(value % schema['multipleOf'], 0)
            elif kind == 'string': self.assertIsInstance(value, str)
            if 'enum' in schema: self.assertIn(value, schema['enum'])
        for name, example in [('VoiceVersion', voice), ('SubtitleVersion', subtitle), ('Version', timeline)]:
            self.assertEqual(set(example), set(schemas[name]['properties']))
            check(schemas[name], example)
        self.assertIn('Huihui', (ROOT / 'tests/m6/AudioVersionIntegration.java').read_text(encoding='utf-8'))
        self.assertIn('sample_rate', (ROOT / 'tests/m7/TimelineVersionIntegration.java').read_text(encoding='utf-8'))

    def test_audio_task_contract(self):
        post = DOC['paths']['/api/v1/slice/tasks']['post']
        schema = post['requestBody']['content']['application/json']['schema']
        self.assertTrue({'AUDIO_TTS', 'AUDIO_ASR'}.issubset(schema['properties']['type']['enum']))
        params = schema['properties']['parameters']
        self.assertTrue({'voiceVersionId', 'text', 'assetId'}.issubset(params['properties']))
        self.assertIn('仅接受 voiceVersionId 和 text', params['description'])
        self.assertIn('仅接受 assetId', params['description'])
        self.assertIn('404', post['responses'])
        for operation, status in ((post, '201'), (post, '200'),
                                  (DOC['paths']['/api/v1/slice/tasks/{id}']['get'], '200'),
                                  (DOC['paths']['/api/v1/slice/tasks/{id}/cancel']['post'], '200')):
            props = operation['responses'][status]['content']['application/json']['schema']['properties']
            self.assertIn('仅在 AUDIO_TTS 任务成功时出现', props['assetId']['description'])
            result = props['result']
            self.assertTrue(result['nullable'])
            self.assertTrue({'objectKey', 'sha256', 'sizeBytes', 'mediaType', 'voiceId', 'engine',
                             'sampleRate', 'channels', 'durationMs', 'assetId', 'inputSha256',
                             'recognizerId', 'segments'}.issubset(result['properties']))
            segment = result['properties']['segments']['items']['properties']
            self.assertEqual(set(segment), {'start_ms', 'end_ms', 'text', 'confidence'})

    def test_reference_workbench_contract(self):
        base = '/api/v1/projects/{projectId}/novel-workbench'
        paths = DOC['paths']
        upload = paths[base + '/references']['post']['requestBody']['content']['multipart/form-data']['schema']
        self.assertEqual(set(upload['required']), {'file', 'encoding'})
        self.assertEqual(set(upload['properties']['encoding']['enum']), {'UTF-8', 'GB18030'})
        mode = paths[base + '/mode']['put']['requestBody']['content']['application/json']['schema']
        self.assertEqual(set(mode['properties']['mode']['enum']), {'CREATION', 'ORIGINAL'})
        settings = paths[base + '/settings/versions']['post']['requestBody']['content']['application/json']['schema']['properties']['content']
        self.assertEqual(set(settings['required']), {'premise', 'world', 'characters', 'conflict'})
        task = paths[base + '/tasks']['post']['requestBody']['content']['application/json']['schema']
        self.assertIn('REFERENCE_NOVEL_POLISH', task['properties']['type']['enum'])
        self.assertIn('REFERENCE_SCRIPT', task['properties']['type']['enum'])
        self.assertEqual(set(DOC['components']['schemas']['ReferenceRange']['required']), {'referenceId', 'start', 'end'})
        decision = paths[base + '/reviews/{taskId}/decision']['post']['requestBody']['content']['application/json']['schema']
        self.assertIn('acceptStale', decision['properties'])
        self.assertIn('ORIGINAL 禁止 REFERENCE_NOVEL_GENERATE', paths[base + '/tasks']['post']['description'])
        quality = DOC['components']['schemas']['ReferenceContentQuality']
        self.assertEqual(quality['properties']['version']['enum'], [2])
        self.assertEqual(set(DOC['components']['schemas']['ReferenceSourceEvidence']['properties']['kind']['enum']), {'FACT','STATEMENT','INFERENCE'})

    def test_security_and_scope(self):
        self.assertEqual(DOC['security'], [{'userBearer': []}, {'sessionCookie': []}])
        self.assertEqual(DOC['paths']['/api/v1/auth/login']['post']['security'], [])
        self.assertEqual(DOC['paths']['/api/v1/accounts']['post']['security'], [{'sessionCookie': [], 'csrfToken': []}])
        for path, ops in DOC['paths'].items():
            self.assertNotIn('/integrations', path)
            for method, op in ops.items():
                if method not in ('get', 'post', 'put', 'patch', 'delete'): continue
                if '/worker/' in path: self.assertEqual(op.get('security'), [{'workerBearer': []}], path)
                else: self.assertNotEqual(op.get('security'), [{'workerBearer': []}], path)
        for path in ('/api/v1/videos', '/api/v1/videos/{id}/run'):
            self.assertIn('503', DOC['paths'][path]['post']['responses'])
        for path, status in (('/api/v1/slice/tasks', '201'), ('/api/v1/worker/register', '200'), ('/api/v1/worker/tasks/claim', '200')):
            self.assertIn(status, DOC['paths'][path]['post']['responses'])
        self.assertIn('firstFrameAssetId', DOC['components']['schemas']['H3TaskParameters']['properties'])
        self.assertIn('204', DOC['paths']['/api/v1/worker/tasks/claim']['post']['responses'])

if __name__ == '__main__': unittest.main()
