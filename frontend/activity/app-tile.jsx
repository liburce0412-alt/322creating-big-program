import React from 'react';

export default function AppTile({ record, className = '' }) {
    const { app, platform } = record;
    const own = platform !== 'manual' && app === 'CampusAI';
    return <span className={['app-tile', platform, className, own && 'campus-tile'].filter(Boolean).join(' ')} aria-hidden="true">
        {own ? <i className="pearl-brand-mark" /> : Array.from(app.split('.').filter(Boolean).pop() || app)[0]}
    </span>;
}
