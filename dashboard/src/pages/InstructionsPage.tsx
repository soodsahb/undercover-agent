// The Instructions page (/instructions). It only displays the two instruction
// texts that the agent follows. There is deliberately no way to edit them here.

import { api } from "../api";
import { Message } from "../components/Message";
import { useLoad } from "../useLoad";

export function InstructionsPage() {
  const { data, error } = useLoad(api.getInstructions);

  return (
    <>
      <h1>Agent instructions</h1>
      <p className="lead">
        What the agent follows when it runs the queue and when it works a claim.
        The policy wording and the claims manual are not here: the agent looks
        up the sections it needs. This page is read only.
      </p>
      {data ? (
        <>
          <section className="panel">
            <h2>Running the queue</h2>
            <pre className="instructions">{data.queue}</pre>
          </section>
          <section className="panel">
            <h2>Working a claim</h2>
            <pre className="instructions">{data.claim}</pre>
          </section>
        </>
      ) : (
        <section className="panel">
          <Message error={error} />
        </section>
      )}
    </>
  );
}
