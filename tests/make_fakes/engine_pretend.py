"""A model that needs no GPU: writes the prompt and its input files into a text file. Some prompts and settings make it misbehave."""
import os
import time


class Engine:
    def __init__(self, worker):
        self.worker, self.well = worker, True

    def note(self, what):
        with open(os.environ['FAKE_COLAB'] + '/ran.log', 'a') as log:
            log.write(f'"{what}"\n')

    def setup(self):
        self.worker.say('Loading a pretend model.')
        self.start()
        return {'download_s': 0.1}

    def start(self):
        self.note('setup')
        self.well = True
        serve = self.worker.config.get('serve')
        if serve == 'hangs':
            time.sleep(600)
        if serve == 'broken' or serve == 'broken once' and not os.path.exists(os.environ['FAKE_COLAB'] + '/broke'):
            open(os.environ['FAKE_COLAB'] + '/broke', 'w').close()
            raise RuntimeError('no such model')

    def alive(self):
        return self.well

    def run(self, job, inputs, out):
        self.note(f'run {job["prompt"]}')
        time.sleep(job['options'].get('seconds', 0))
        if 'fail' in job['prompt']:
            raise ValueError('the prompt asked for a failure')
        if 'too big' in job['prompt']:
            self.well = False
        if not self.well:
            raise ConnectionRefusedError('nobody answers')
        if 'crash' in job['prompt']:
            os._exit(137)
        for i in range(job['options'].get('count', 1)):
            seen = [f'{p.name}:{p.read_text()}' for p in sorted(inputs.iterdir())]
            if 'fill' in self.worker.config:
                seen.append(' '.join(self.worker.config['fill'].values()))
            (out / f'{i}.txt').write_text('\n'.join([job['prompt'], *seen]))
        return {'note': 'made it'}

    def close(self):
        pass
