// The agent's to-do list for the current run, shown on the queue page. The queue
// agent writes this list and updates it as it works. If there has been no run yet,
// nothing is drawn.

import { Link } from "react-router";
import { api } from "../api";
import { REFRESH_MS, useLoad } from "../useLoad";
import { TodoChip } from "./Chips";

export function TodoList() {
  const { data: run } = useLoad(api.getCurrentRun, REFRESH_MS);
  if (!run) return null;

  return (
    <section className="panel" aria-labelledby="todo-title">
      <h2 id="todo-title">The agent's to-do list</h2>
      <p className="muted small">
        Run {run.run_id}, up to {run.cap} claims.
        {run.finished_at ? " Finished." : " Working."}
      </p>
      {run.todos.length === 0 ? (
        <p className="muted">The agent has not planned its work yet.</p>
      ) : (
        <ol className="todo-list">
          {run.todos.map((todo) => (
            <li className="todo" key={todo.claim_id}>
              <Link className="mono" to={`/claims/${todo.claim_id}`}>
                {todo.claim_id}
              </Link>
              <span>{todo.text}</span>
              <TodoChip status={todo.status} />
            </li>
          ))}
        </ol>
      )}
      {run.summary && <p className="story">{run.summary}</p>}
    </section>
  );
}
