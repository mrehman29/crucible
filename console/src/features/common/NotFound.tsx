import { Link } from 'react-router-dom';
import { StateMessage } from '../../components/ui';
import { usePageMeta } from '../../app/shellData';

export function NotFound() {
  usePageMeta([{ label: 'Not found' }]);
  return (
    <StateMessage icon="alert" title="Page not found" action={<Link className="btn" to="/">Go to Home</Link>}>
      There is no Console page at this address.
    </StateMessage>
  );
}
