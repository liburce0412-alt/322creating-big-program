import React, { useState } from 'react';
import { suggestedNames } from './project-model.mjs';

export default function ProjectField({ value, onChange, names = [], app = '', title, required = false }) {
    const [showAll, setShowAll] = useState(false);
    const choices = suggestedNames(names, app, title);
    const matches = choices.filter(name => name.toLowerCase().includes(value.trim().toLowerCase()));
    const options = matches.length && !choices.includes(value) ? matches : choices;
    return <>
        <label>项目或课程
            <input name="project" value={value} onChange={event => onChange(event.target.value)} maxLength={256}
                required={required} placeholder={required ? '输入名称，如数据结构' : '选填，如数据结构'} />
        </label>
        {options.length > 0 && <div className="entry-tools project-options" aria-label="快捷选择项目或课程">
            {options.slice(0, showAll ? options.length : 5).map(name => <button type="button" key={name}
                aria-pressed={name === value} title={name} onClick={() => onChange(name)}><span>{name}</span></button>)}
            {options.length > 5 && <button type="button" aria-expanded={showAll} onClick={() => setShowAll(!showAll)}>
                {showAll ? '收起' : '更多名称'}</button>}
        </div>}
    </>;
}
