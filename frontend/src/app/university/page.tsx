import type { Metadata } from 'next';
import Dashboard from './Dashboard';

export const metadata: Metadata = {
  title: 'University analytics · Meridian',
  description:
    'Explore public university enrollment, faculty, staff and forecasts using NCES IPEDS data.',
};

export default function UniversityPage() {
  return <Dashboard />;
}
