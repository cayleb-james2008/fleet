"""A model that needs no GPU: writes the prompt and its input files into a text file."""
import time


class Engine:
    def __init__(self, worker):
        self.worker = worker

    def setup(self):
        self.worker.say('Loading a pretend model.')
        with open(self.worker.root / 'setups.log', 'a') as log:
            log.write('setup\n')
        if self.worker.config.get('serve') == 'broken':
            raise RuntimeError('no such model')
        return {'download_s': 0.1}

    def run(self, job, inputs, out):
        if 'fail' in job['prompt']:
            raise ValueError('the prompt asked for a failure')
        time.sleep(job['options'].get('seconds', 0))
        for i in range(job['options'].get('count', 1)):
            seen = [f'{p.name}:{p.read_text()}' for p in sorted(inputs.iterdir())]
            if 'fill' in self.worker.config:
                seen.append(' '.join(self.worker.config['fill'].values()))
            (out / f'{i}.txt').write_text('\n'.join([job['prompt'], *seen]))
        return {'note': 'made it'}

    def close(self):
        pass
